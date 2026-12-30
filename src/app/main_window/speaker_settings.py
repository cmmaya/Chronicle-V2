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

from .sidebar import folder_label

logger = logging.getLogger("src.app.window")


class SpeakerSettingsDialog(SettingsDialog):
    def _build_audio(self, layout) -> str:
        description = super()._build_audio(layout)
        name = QLineEdit(self.draft._get_preference("speaker_display_name", ""))
        name.setPlaceholderText("Your name")
        name.setAccessibleName("Speaker display name")
        name.textChanged.connect(
            lambda: self.draft._set_preference("speaker_display_name", name.text().strip()))
        layout.addWidget(_SettingCard(
            "Speaker display name",
            "Use this name for the main microphone speaker when that speaker has no name yet.",
            name))
        suggestions = PixelToggle(self.draft._get_preference("suggest_speaker_names", True))
        suggestions.toggled.connect(
            lambda enabled: self.draft._set_preference("suggest_speaker_names", enabled))
        layout.addWidget(_SettingCard(
            "Suggest speaker names",
            "Offer names from earlier sessions while you rename a speaker.",
            suggestions))
        return description

    def _build_library(self, layout):
        self._add_folder_settings(layout)
        self._add_notepad_settings(layout)
        return super()._build_library(layout)

    def _add_folder_settings(self, layout):
        """Folders and tags (BU190): default folder, tag chips, folder editor."""
        window = self._window
        default_folder = QComboBox()
        default_folder.addItem("Unfiled", None)
        for folder in window._list_folders():
            default_folder.addItem(folder_label(folder), folder["id"])
        default_folder.setCurrentIndex(max(0, default_folder.findData(window._new_session_folder_id())))
        default_folder.currentIndexChanged.connect(
            lambda: self.draft._set_preference("new_session_folder_id", default_folder.currentData()))
        explorer_layout = QComboBox()
        explorer_layout.addItem("List", "list")
        explorer_layout.addItem("Cards", "cards")
        explorer_layout.setCurrentIndex(max(0, explorer_layout.findData(
            self.draft._get_preference("sessions_explorer_layout", "list"))))
        explorer_layout.currentIndexChanged.connect(
            lambda: self.draft._set_preference("sessions_explorer_layout", explorer_layout.currentData()))
        show_tags = PixelToggle(self.draft._get_preference("show_tags_on_cards", True))
        show_tags.toggled.connect(lambda value: self.draft._set_preference("show_tags_on_cards", value))
        manage = QPushButton("Manage folders…")
        manage.clicked.connect(lambda: window._manage_folders_dialog(self))
        for title, detail, control in (
            ("Default folder for new sessions",
             "Start Session files new sessions here; picking another folder there updates it.",
             default_folder),
            ("Sessions layout", "Browse sessions as a list or cards; your last choice is remembered.", explorer_layout),
            ("Show tags on session cards", "Show each session's tags in the Sessions explorer.", show_tags),
            ("Folders", "Rename folders and set their colour, icon and kind (project or course).", manage),
        ):
            control.setAccessibleName(title)
            layout.addWidget(_SettingCard(title, detail, control))

    def _add_notepad_settings(self, layout):
        window = self._window
        position = QComboBox()
        for label, value in (("Tab", "tab"), ("Side panel", "side"), ("Detached window", "detached")):
            position.addItem(label, value)
        position.setCurrentIndex(max(0, position.findData(
            self.draft._get_preference("notepad_position", "tab"))))
        position.currentIndexChanged.connect(
            lambda: self.draft._set_preference("notepad_position", position.currentData()))
        position_title = 'Notepad position'
        position_detail = 'Choose where Notes opens beside the transcript.'
        if hasattr(window, 'dock_workspace') and not theme.is_pixel():
            position = QLabel('Drag a tab to either side to split, or to the top for a single view.')
            position.setWordWrap(True)
            position_title = 'Workspace panes'
            position_detail = 'Switch tabs in single view; drag to either side to keep Chat beside Notes or Transcript.'
        size = QSpinBox()
        size.setRange(8, 32)
        size.setValue(self.draft._get_preference("notepad_font_size", 12))
        size.valueChanged.connect(
            lambda value: self.draft._set_preference("notepad_font_size", value))
        timestamps = PixelToggle(self.draft._get_preference("notepad_timestamps", True))
        timestamps.toggled.connect(
            lambda value: self.draft._set_preference("notepad_timestamps", value))
        hotkey = QKeySequenceEdit(QKeySequence(self.draft._get_preference("notepad_hotkey", DEFAULT_HOTKEY)))
        hotkey.setMaximumSequenceLength(1)
        hint = "Focus Notes while recording. Leave empty to turn off the shortcut."
        hotkey_card = _SettingCard("Notes focus shortcut", hint, hotkey)
        feedback = QLabel()
        feedback.setWordWrap(True)
        hotkey_card.body.addWidget(feedback)

        def validate_hotkey():
            spec = hotkey.keySequence().toString(QKeySequence.PortableText)
            if spec:
                try:
                    if is_reserved_by_windows(*parse_hotkey(spec)) or spec == SCREENSHOT.get("global_hotkey"):
                        raise ValueError
                except ValueError:
                    message = "Choose an unused shortcut with a modifier, such as Ctrl+Shift+N."
                    feedback.setText(message)
                    return message
            feedback.clear()
            return None

        hotkey.keySequenceChanged.connect(lambda sequence: self.draft._set_preference(
            "notepad_hotkey", sequence.toString(QKeySequence.PortableText)))
        self._validators.append(("notepad_hotkey", "Library", hotkey, validate_hotkey))
        for title, detail, control in (
            (position_title, position_detail, position),
            ("Notepad font size", "Set the size of the text you type in Notes.", size),
            ("Show note timestamps", "Hover over a note to see its time and nearby transcript.", timestamps),
        ):
            control.setAccessibleName(title)
            layout.addWidget(_SettingCard(title, detail, control))
        hotkey.setAccessibleName("Notes focus shortcut")
        layout.addWidget(hotkey_card)
        add_study_settings(layout, self.draft, _SettingCard)  # BU199
