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


class AssistantQueryThread(QThread):
    """Thread for running assistant queries asynchronously."""

    # Signals to communicate with the main thread
    finished_signal = Signal(object)  # Emits the AnswerResponse
    error_signal = Signal(str)  # Emits error message
    delta_signal = Signal(str)  # Emits the answer so far, while it streams

    def __init__(self, assistant_service, question, agent_id, explicit_scope, active_session_id, selected_session_id, conversation_id, system_instruction=None, persist=True, use_context=True, model=None, stream=False, reasoning_effort=None, max_tokens=None, task="assistant", folder_id=None, sources=None, presentation=None):
        super().__init__()
        self.sources = sources  # BU228: answer-mode sources, None = all
        self.folder_id = folder_id  # BU190: Folder scope
        self.task = task  # BU186: per-feature model from Settings > AI
        self.max_tokens = max_tokens or None
        self.model = model or None
        self.stream = stream
        self.reasoning_effort = reasoning_effort or None
        # False sends no session context at all (General mode).
        self.use_context = use_context
        self.assistant_service = assistant_service
        self.question = question
        self.agent_id = agent_id
        self.presentation = (configured_evidence_presentation(assistant_service, agent_id)
                             if system_instruction is None else presentation)
        self.explicit_scope = explicit_scope
        self.active_session_id = active_session_id
        self.selected_session_id = selected_session_id
        self.conversation_id = conversation_id
        # BU116: a live answer runs the chat panel's agent under a different
        # system instruction. None is the chat panel's own ask flow, unchanged.
        self.system_instruction = system_instruction
        # False keeps the answer out of the saved conversations (live answers).
        self.persist = persist

    def _effective_agent_id(self) -> str:
        """The agent id this query asks under.

        This is where the BU116 instruction override enters. ``ask_async``
        takes an agent id, not a system instruction, and widening it would mean
        editing ``assistant/service.py``, which is outside this BU - so the
        thread instead derives an agent from the chat panel's own (same model,
        same everything else, different prompt) and registers it in the
        service's agent registry under a private id. The id is a digest of the
        instruction, so two answer modes in flight at once get two entries and
        re-registering the same instruction rewrites the same value. Nothing
        lists these ids, so the agent picker never shows them.
        """
        if not self.system_instruction:
            return self.agent_id

        agents = getattr(self.assistant_service, '_agents', None)
        if agents is None:
            return self.agent_id
        base = agents.get(self.agent_id) or agents.get(
            ASSISTANT_AGENTS.get('default')) or {}
        digest = hashlib.sha1(self.system_instruction.encode('utf-8')).hexdigest()[:8]
        derived_id = f"{self.agent_id}::live:{digest}"
        # The caller passes its own sources, length and model; drop the mode's.
        base = {k: v for k, v in base.items()
                if k not in ('sources', 'use_context', 'max_tokens', 'answer_model')}
        agents[derived_id] = dict(base, system_instruction=self.system_instruction,
                                  presentation=self.presentation)
        return derived_id

    def run(self):
        """Run the async assistant query in a separate thread."""
        import asyncio

        agent_id = self._effective_agent_id()
        # Other assistant tasks can use the desktop service while a folder
        # question runs. Give this request its own retrieval state.
        service = (copy(self.assistant_service) if isinstance(self.folder_id, tuple)
                   else self.assistant_service)
        streamed = []

        def on_delta(text):
            streamed.append(text)
            self.delta_signal.emit("".join(streamed))

        async def run_query():
            if isinstance(self.folder_id, tuple) and not folder_session_ids(service._db, self.folder_id):
                return AnswerResponse(success=True, answer="The selected folders contain no sessions.")
            folder = {} if self.folder_id is None else {"folder_id": self.folder_id}
            if self.sources is not None:
                folder["sources"] = tuple(self.sources)
            return await service.ask_async(
                **folder,
                question=self.question,
                agent_id=agent_id,
                explicit_scope=self.explicit_scope,
                active_session_id=self.active_session_id,
                selected_session_id=self.selected_session_id,
                conversation_id=self.conversation_id,
                persist=self.persist,
                use_context=self.use_context,
                model=self.model,
                on_delta=on_delta if self.stream else None,
                reasoning_effort=self.reasoning_effort,
                max_tokens=self.max_tokens,
                task=self.task,
            )

        try:
            # Run the async function in a new event loop
            response = asyncio.run(run_query())
            self.finished_signal.emit(response)
        except Exception as e:
            self.error_signal.emit(str(e))
        finally:
            # assistant_service holds the DB and opened a connection for this
            # thread; release it before the thread exits (_db is private, but
            # this is the one place outside the service that needs it).
            db = getattr(self.assistant_service, '_db', None)
            if db is not None and hasattr(db, 'release_thread_connection'):
                db.release_thread_connection()


class RagBackfillThread(QThread):
    """Background thread for the BU091 corpus backfill / reindex.

    Never touches the UI directly - it only emits signals. The backfill itself
    is idempotent and resumable, so a killed thread leaves a repairable state.
    """

    progress_signal = Signal(int, int)   # (done, total)
    finished_signal = Signal(object)     # summary dict
    error_signal = Signal(str)

    def __init__(self, db, force: bool = False):
        super().__init__()
        self._db = db
        self._force = force

    def run(self):
        try:
            from ...rag.migration import backfill_corpus
            summary = backfill_corpus(
                self._db,
                progress_callback=lambda done, total: self.progress_signal.emit(done, total),
                force=self._force,
            )
            self.finished_signal.emit(summary)
        except Exception as e:  # noqa: BLE001
            self.error_signal.emit(str(e))
        finally:
            self._db.release_thread_connection()
