"""MainWindow mute methods, moved verbatim from src/app/window.py (BU272)."""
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

from ..window import _MUTE_BUTTON_SIZE, _MUTE_ROW_SPACING, _MUTE_ROW_WIDTH, _MUTE_TOGGLES  # defined in window.py before the mixins load

logger = logging.getLogger("src.app.window")


class MuteMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _restore_muted_sources(self):
        """Start every run with the mic and system audio both on.

        The mute state is deliberately not remembered between runs: coming
        back from a restart with a source still muted and recording an hour
        of silence is the failure this avoids.
        """
        if self.session_manager is None:
            return

        for source, *_rest in _MUTE_TOGGLES:
            self.session_manager.set_source_muted(source, False)
        self._update_mute_controls()

    def _build_mute_toggle_row(self) -> QWidget:
        """Build the mic / system-audio mute toggles (BU118).

        The buttons mirror SessionManager's mute state rather than owning it:
        the un-slashed icon means the source is live, the slashed one means its
        audio is being dropped. They are clickable before a session exists -
        the choice is remembered and handed to the recorder when recording
        starts, so a source can be silenced *before* hitting record.
        """
        row = QWidget()
        row.setFixedWidth(_MUTE_ROW_WIDTH)
        row_layout = QHBoxLayout(row)
        # Top inset 8 + the panel's 4px top margin = 12, matching the 12px
        # right margin so the toggles sit equally off both edges.
        row_layout.setContentsMargins(0, 8, 0, 0)
        row_layout.setSpacing(_MUTE_ROW_SPACING)

        self._mute_buttons = {}
        self._muted_sources = {}
        for source, _label, _on_icon, _off_icon, fallback in _MUTE_TOGGLES:
            button = PixelToolButton(compact=True)
            button.setFixedSize(_MUTE_BUTTON_SIZE, _MUTE_BUTTON_SIZE)
            button.setIconSize(QSize(22, 22) if theme.is_pixel() else QSize(16, 16))
            button.setText(fallback)
            button.clicked.connect(partial(self._on_mute_toggle_clicked, source))
            self._mute_buttons[source] = button
            self._muted_sources[source] = False
            row_layout.addWidget(button)

        self._refresh_mute_button_faces()
        # Slightly see-through so the toggles don't compete with the chat.
        opacity = QGraphicsOpacityEffect(row)
        opacity.setOpacity(0.7)
        if theme.is_pixel():
            row.setGraphicsEffect(opacity)
        return row

    def _refresh_mute_button_faces(self):
        """Point each toggle's icon and tooltip at what clicking it will do."""
        for source, label, on_icon, off_icon, _fallback in _MUTE_TOGGLES:
            button = self._mute_buttons.get(source)
            if button is None:
                continue
            muted = self._muted_sources.get(source, False)
            filename = off_icon if muted else on_icon
            if theme.is_pixel():
                button.setIcon(self._make_icon(filename))
            else:
                from ..workspace import semantic_icon
                button.setIcon(semantic_icon(filename, "workspace_accent") or self._make_icon(filename))
            button.setToolTip(f"{'Unmute' if muted else 'Mute'} {label.lower()}")

    def _update_mute_controls(self):
        """Sync the toggles with SessionManager. Called from _update_ui_state."""
        if not getattr(self, '_mute_buttons', None) or self.session_manager is None:
            return

        for source, *_rest in _MUTE_TOGGLES:
            # The manager is the source of truth - it holds the state across
            # sessions and hands it to each new recorder - so the UI never
            # invents a mute or has to reset one.
            self._muted_sources[source] = self.session_manager.is_source_muted(source)
        self._refresh_mute_button_faces()

    def _on_mute_toggle_clicked(self, source: str):
        """Toggle one capture source's mute (BU118).

        Works with no session: the manager remembers the choice and applies it
        to the recorder it builds when recording starts.
        """
        if self.session_manager is None:
            return

        label = next((t[1] for t in _MUTE_TOGGLES if t[0] == source), source)
        target = not self._muted_sources.get(source, False)
        try:
            applied = self.session_manager.set_source_muted(source, target)
        except Exception as e:
            logger.error(f'Failed to set {source} mute: {e}')
            self._on_status_update(f'Failed to mute {label.lower()}: {e}', is_error=True)
            applied = False

        if not applied:
            # set_source_muted already said why; leave the button as it was so
            # it never claims a mute that capture never got.
            self._update_mute_controls()
            return

        self._muted_sources[source] = target
        self._refresh_mute_button_faces()

        state = 'muted' if target else 'unmuted'
        session = self.session_manager.get_active_session()
        recording = bool(session and session.status == Session.STATUS_ACTIVE)
        suffix = '' if recording else ' (applies when recording starts)'
        self._on_status_update(f'{label} {state}{suffix}')
