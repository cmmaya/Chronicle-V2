"""Moved verbatim from src/app/window.py (BU272)."""
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, 
                                QHBoxLayout, QPushButton, QLabel, QStatusBar,
                                QMessageBox, QApplication, QListWidget, QGroupBox,
                                QListWidgetItem, QMenu, QTableWidget, QTableWidgetItem,
                                QHeaderView, QComboBox, QDialog, QTextBrowser, QScrollArea, 
                                QGridLayout, QTextEdit, QCheckBox,
                                QFrame, QAbstractItemView, QSplitter, QLineEdit, QCompleter,
                                QToolButton, QToolBar, QBoxLayout, QSizePolicy, QInputDialog,
                                QTabWidget, QButtonGroup, QGraphicsOpacityEffect, QFileDialog,
                                QProgressBar, QSpinBox, QKeySequenceEdit, QStackedWidget,
                                QStyledItemDelegate, QStyle)
from PySide6.QtCore import (Qt, QTimer, Slot, QThread, Signal,
                             QSize, QPoint, QRect, QStandardPaths, QModelIndex,
                             QPropertyAnimation, QEasingCurve, QObject, QEvent, QMimeData, QTranslator, QSignalBlocker)
from PySide6.QtGui import (QAction, QPixmap, QColor, QIcon, QShortcut, QKeySequence, QFont,
                           QFontMetrics, QStandardItem, QStandardItemModel)
from typing import Optional, Callable
from copy import copy
from dataclasses import dataclass
from functools import partial
from itertools import islice
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from ..templates_dialog import TemplateSessionManager, fill_template_combo
from ..documents_dialog import SessionDocumentsDialog
from ..action_items_dialog import ActionItemsDialog
from ..start_session_popover import StartSessionPopover, default_session_name
from ..pixel_theme import app_qss, asset_path
from .. import theme
from ... import model_manager, paths, preferences
from ..pixel_widgets import (
    PixelPanel, PixelSectionTitle, PixelButton, PixelToolButton, PixelScopePrompt,
    PixelFindBar, PixelCollapsibleSection, aligned_bubble, aligned_bubble_with_time,
    bubble_of_row, NAVY_INNER, PixelConversationDelegate, PixelChatInput,
    parse_summary_sections, pixel_mini_button, PixelSessionCard, pixel_filter_chip,
    pixel_group_header, transcript_gap_separator, pixel_empty_hint,
    PixelAnswerCard, PixelCandidateCard,
    pixel_spend_chip, pixel_rail_notice, pixel_group_label,
    format_answer_html, chat_markdown_to_html, PixelDropOverlay,
    PixelDocumentBadge, PixelDocumentsChip, REMOVED_DOCUMENT_LABEL,
    PixelTitleBar, PixelResizeFrame, set_accent, enable_native_snap, snap_overhang,
    PixelDueDateCard, PixelDueDateList, PixelSearchResultCard, search_snippet,
    corporate_button_qss,
)
from ...audio_capture.core import ChunkedAudioRecorder
from ...audio.importer import SUPPORTED_EXTENSIONS as UPLOAD_AUDIO_EXTENSIONS
from ...audio.session_audio import AUDIO_REMOVED
from ...transcription.engines import LanguageHintEngine, TranscriptText, get_engine
from ..settings_dialog import interface_text
from ...transcription.worker import TranscriptionWorker
from ...transcription.text_import import SUPPORTED_EXTENSIONS as UPLOAD_TRANSCRIPT_EXTENSIONS
from ..session import Session
from ..session_manager import PROCESSING_LIGHT, default_processing_mode, live_engine_preferences
from ...summarization import SummaryGenerator
from ...summarization.templates import load_sections, parse_custom_summary, parse_template_summary
from ...config import (ASSISTANT_AGENTS, SESSION, SCREENSHOT, ALLOWED_MODELS,
                      SESSION_DOCUMENTS, get_selected_model,
                      set_selected_model)
from ..chat_presentation import chat_font_css
from ...assistant.answer_modes import configured_evidence_presentation, stored_evidence_presentation
from ...assistant.screenshot_contract import parse_screenshot_refs
from ...assistant.document_contract import parse_document_refs
from ...assistant.session_documents import (
    attachment_extensions, extract_attachment, is_allowed_attachment,
)
from ...assistant.scope_offer import (
    format_scope_offer_prompt,
    decline_scope_offer as apply_scope_offer_decline,
)
from ..screenshot_viewer import ScreenshotViewer
from ..settings_dialog import (
    PixelToggle, SettingsDialog, TRANSCRIPTION_SERVICES, _SettingCard,
    apply_ai_preferences, on_battery,
)
from ...export import exporter
from ..calendar_dialog import DueDateSender
from ...calendar_sync.due_dates import parse_due_date_entries
from ..notepad import DEFAULT_HOTKEY, SessionGlobalHotkey, SessionNotepad
from ..study_dialog import StudyDialog, add_study_settings  # BU199
from ..companion import CompanionBridge, CompanionWindow  # BU223
from ..companion.window import ON_TOP_PREF as COMPANION_ON_TOP_PREF  # BU223
from ..companion.window import SESSION_START_WINDOW_PREF, STARTUP_WINDOW_PREF
from ...screenshots.hotkeys import ClipboardDeduper, is_reserved_by_windows, parse_hotkey
from ..workspace import WorkspaceNavigation, WorkspaceSidebar, semantic_icon
from ..ui_kit.editorial import ResponsiveActionRow, editorial_action, editorial_font
from ..workspace.docking import DockWorkspace
from ..workspace.folder_scope import FolderScopeAssistant, choose_folders
from ...assistant.service import AnswerResponse
from ...search.folders import folder_names, folder_session_ids, keyword_rows

logger = logging.getLogger("src.app.window")

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
on_battery = WindowName("on_battery")



class _CloudLiveEngine:
    """Bind language and keep transcript context out of cloud requests."""

    def __init__(self, engine, preferences):
        self._engine = engine
        self._language = preferences.get("transcription_language") or None
        self.detected_language = None
        self._battery_only = preferences.get("transcription_battery_only", False)

    def __getattr__(self, name):
        return getattr(self._engine, name)

    def transcribe_file(self, path, language=None, prompt=None):
        if self._battery_only and on_battery() is not True:
            return ""  # The local finalization pass will pick up this chunk.
        text = self._engine.transcribe_file(path, language=self._language)
        self.detected_language = getattr(text, "detected_language", None)
        return text


class _RecordingTranscriptionWorkers:
    """Keep the local worker and route opt-in cloud recordings by session ID.

    Stopping one session can leave queued work while another session starts.
    Preloads follow the current session, but queued chunks always keep their
    original worker.
    """

    def __init__(self, manager, local):
        self._manager = manager
        self._local = local
        self._cloud = {}

    def bind(self, session_id, preferences):
        if preferences.get("transcription_battery_only") and on_battery() is not True:
            return
        engine = get_engine(preferences, db=self._manager.db, session_id=session_id,
                            on_status=self._manager._update_status)
        if not engine.is_local:
            live_engine = _CloudLiveEngine(engine, preferences)
            def on_result(result_session, source, chunk, result):
                if live_engine.detected_language:
                    result["text"] = TranscriptText(result["text"], live_engine.detected_language)
                self._manager._on_live_result(result_session, source, chunk, result)

            worker = TranscriptionWorker(
                None, on_result=on_result,
                on_status=self._manager._update_status, engine=live_engine,
            )
            self._cloud[session_id] = (worker, live_engine)

    def provider_names(self):
        return {TRANSCRIPTION_SERVICES[engine.name][0]
                for _worker, engine in self._cloud.copy().values()}

    def has_cloud_worker(self, session_id):
        return session_id in self._cloud

    def _for_session(self, session_id):
        route = self._cloud.get(session_id)
        return route[0] if route else self._local

    def preload(self):
        session = self._manager.current_session
        self._for_session(session.id if session else None).preload()

    def submit(self, session_id, source, chunk):
        self._for_session(session_id).submit(session_id, source, chunk)

    def pending(self, session_id=None):
        if session_id is not None:
            return self._for_session(session_id).pending(session_id)
        return self._local.pending() + sum(
            worker.pending() for worker, _engine in self._cloud.copy().values())

    def wait_idle(self, session_id):
        return self._for_session(session_id).wait_idle(session_id)

    def forget_session(self, session_id):
        route = self._cloud.get(session_id)
        if route is None:
            self._local.forget_session(session_id)
            return
        worker, engine = route
        worker.stop()
        if self._cloud.pop(session_id, None):
            engine.unload()

    def stop(self, drain_timeout):
        for session_id, (worker, engine) in self._cloud.copy().items():
            worker.stop(drain_timeout=drain_timeout)
            if not worker.is_running and self._cloud.pop(session_id, None):
                engine.unload()
        return self._local.stop(drain_timeout=drain_timeout)


class _RecordingSessionManager(TemplateSessionManager):
    def __init__(self, *args, read_preferences, **kwargs):
        self._read_transcription_preferences = read_preferences
        self._finalizing_cloud_sessions = set()
        self._starting_language = None
        super().__init__(*args, **kwargs)
        self._worker = _RecordingTranscriptionWorkers(self, self._worker)
        processor_factory = self.transcription_processor_factory

        def make_processor(session_path, db):
            session_path = Path(session_path)
            language = self._session_language(session_path)
            if self._starting_language is not None:
                language = self._store_session_language(session_path)
            return processor_factory(str(session_path), db=db,
                                     engine=LanguageHintEngine(get_engine(), language))

        self.transcription_processor_factory = make_processor

    def _session_language(self, session_path):
        try:
            return json.loads((session_path / "transcription_language.json").read_text()) or None
        except (OSError, ValueError):
            return self._read_transcription_preferences().get("transcription_language")

    def start_session(self, *args, transcription_language=None, **kwargs):
        self._starting_language = (
            transcription_language if transcription_language is not None
            else self._read_transcription_preferences().get("transcription_language") or "")
        try:
            return super().start_session(*args, **kwargs)
        finally:
            self._starting_language = None

    def _store_session_language(self, session_path):
        file = session_path / "transcription_language.json"
        language = self._starting_language or None
        temporary = file.with_suffix(".tmp")
        temporary.write_text(json.dumps(language), encoding="utf-8")
        temporary.replace(file)
        return language

    def _live_callback_for(self, session_id):
        # BU180: Live forces this computer, Live (cloud) the cloud service.
        preferences = live_engine_preferences(
            self.session_processing_mode(session_id), self._read_transcription_preferences())
        preferences["transcription_language"] = (
            self._starting_language if self._starting_language is not None
            else self._session_language(self._get_session_path(session_id)))
        self._worker.bind(session_id, preferences)
        return super()._live_callback_for(session_id)

    def cloud_transcription_providers(self):
        return self._worker.provider_names()

    def finalize_session(self, session_id, auto_transcribe=True):
        if not self._worker.has_cloud_worker(session_id):
            return super().finalize_session(session_id, auto_transcribe=auto_transcribe)
        self._finalizing_cloud_sessions.add(session_id)
        try:
            return super().finalize_session(session_id, auto_transcribe=auto_transcribe)
        finally:
            try:
                # Base finalization can exit early if the session was deleted.
                if self._worker.has_cloud_worker(session_id):
                    self._worker.wait_idle(session_id)
                    self._worker.forget_session(session_id)
            finally:
                self._finalizing_cloud_sessions.discard(session_id)

    def resume_stopped_session(self, session_id):
        if (session_id in self._finalizing_cloud_sessions
                or self._worker.has_cloud_worker(session_id)):
            self._update_status("Wait for this session to finish processing before resuming it.",
                                is_error=True)
            return None
        return super().resume_stopped_session(session_id)
