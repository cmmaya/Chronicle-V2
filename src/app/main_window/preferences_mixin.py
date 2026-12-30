"""MainWindow preferences methods, moved verbatim from src/app/window.py (BU272)."""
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

from .speaker_settings import SpeakerSettingsDialog
from .sidebar import folder_label

logger = logging.getLogger("src.app.window")

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QMenu = WindowName("QMenu")
set_selected_model = WindowName("set_selected_model")


class PreferencesMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _create_settings_actions(self):
        """Create the settings state the Settings pop-up edits (BU128).

        These used to live in a QMenuBar. They are still checkable QActions
        because other code reads ``isChecked()`` / toggles ``setEnabled``; the
        pop-up flips them with ``trigger()`` so these handlers still persist.
        """
        self.live_transcription_action = QAction('Enable Live Transcription', self)
        self.live_transcription_action.setCheckable(True)
        self.live_transcription_action.setChecked(True)
        self.live_transcription_action.triggered.connect(lambda checked: self._on_live_transcription_toggled(checked))

        self.auto_summary_action = QAction('Auto-generate Summary', self)
        self.auto_summary_action.setCheckable(True)
        self.auto_summary_action.setChecked(True)
        self.auto_summary_action.triggered.connect(lambda checked: self._on_auto_summary_toggled(checked))

        # Show/hide the one-line app log under the chat input bar
        self.show_app_logs_action = QAction('Show Log Messages', self)
        self.show_app_logs_action.setCheckable(True)
        self.show_app_logs_action.setChecked(True)
        self.show_app_logs_action.triggered.connect(self._on_show_app_logs_toggled)

        # Reindex all RAG content (BU091) - recovery for a stale/corrupt index
        self._reindex_action = QAction('Reindex All (RAG)...', self)
        self._reindex_action.triggered.connect(self._on_reindex_all_clicked)

        # Where chronicle.log lives (BU125); the Help menu's job now that
        # there is no menu bar - shown on the Settings > Maintenance page.
        self._open_log_folder_action = QAction('Open Log Folder', self)
        self._open_log_folder_action.triggered.connect(self._open_log_folder)

        self._settings_dialog = None
        # Set when the user asks to restart (theme change, BU129); main()
        # relaunches the app once the event loop has exited.
        self.restart_requested = False
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._open_settings_dialog)

    def _get_preferences_path(self):
        """Get the path to the preferences file."""
        return str(preferences.path())

    def _read_preferences(self) -> dict:
        """Raw preferences dict from disk, or {} if there is nothing readable."""
        return preferences.read(self._get_preferences_path())

    def _write_preferences(self, prefs: dict) -> bool:
        """Write the whole preferences dict, atomically (BU119, BU269)."""
        try:
            preferences.replace_all(prefs, self._get_preferences_path())
            return True
        except Exception as e:
            logger.error(f"Failed to save preferences: {e}")
            return False

    def _load_preferences(self):
        """Load preferences from file."""
        prefs = self._read_preferences()
        # BU119: restored even with an otherwise empty file, so a hand-written
        # preferences.json holding only one of these still takes effect.
        self._restore_selected_model(prefs)
        apply_ai_preferences(prefs)  # BU186: AI service, URLs, per-feature models
        self._restore_transcription_filter(prefs)
        if not prefs:
            return {'enable_live_transcription': True, 'auto_summary_after_stop': True}
        # Also update SESSION config for session_manager
        SESSION['auto_summary_after_stop'] = prefs.get('auto_summary_after_stop', True)
        # Set menu actions state
        if hasattr(self, 'live_transcription_action'):
            self.live_transcription_action.setChecked(prefs.get('enable_live_transcription', True))
        if hasattr(self, 'auto_summary_action'):
            self.auto_summary_action.setChecked(prefs.get('auto_summary_after_stop', True))
        if hasattr(self, 'show_app_logs_action'):
            self.show_app_logs_action.setChecked(bool(prefs.get('show_app_logs', True)))
        return prefs

    def _restore_selected_model(self, prefs: dict):
        """Put the stored answering model back in force.

        `set_selected_model` validates against ALLOWED_MODELS, so a model that
        has since been removed from the list leaves DEFAULT_MODEL in place
        instead of pointing every call at something that no longer exists.
        """
        stored = prefs.get('selected_model')
        if not stored:
            return
        if not set_selected_model(stored):
            logger.warning(f"Stored model {stored!r} is not allowed; keeping {get_selected_model()}")

    def _save_preferences(self):
        """Save preferences to file.

        Merges onto whatever is already on disk rather than rewriting the file
        from the two menu toggles, so settings owned by other parts of the UI
        (the detached window's layout, BU112) survive a menu toggle.
        """
        # Use menu actions state (they always exist)
        enable_live = self.live_transcription_action.isChecked() if hasattr(self, 'live_transcription_action') else True
        auto_summary = self.auto_summary_action.isChecked() if hasattr(self, 'auto_summary_action') else True
        prefs = self._read_preferences()
        prefs['enable_live_transcription'] = enable_live
        prefs['auto_summary_after_stop'] = auto_summary
        self._write_preferences(prefs)
        # Also update SESSION config for session_manager
        SESSION['auto_summary_after_stop'] = auto_summary

    def _update_preferences(self, values: dict):
        """Merge ``values`` into preferences.json and write it back."""
        try:
            preferences.update(self._get_preferences_path(), **values)
        except Exception as e:
            logger.error(f"Failed to save preferences: {e}")

    def _get_preference(self, key: str, default=None):
        """One preference value, or ``default`` when unset (BU171)."""
        return self._read_preferences().get(key, default)

    def _set_preference(self, key: str, value) -> None:
        """Persist one preference value (BU171)."""
        self._update_preferences({key: value})

    def _set_notepad_preference(self, key, value):
        self._set_preference(key, value)
        self._apply_notepad_preferences()
        self._sync_notes_shortcut(getattr(self, "_is_recording", False))

    def _apply_notepad_preferences(self):
        if self._notepad is None:
            return
        self._notepad.set_font_size(self._get_preference("notepad_font_size", 12))
        self._notepad.timestamps = self._get_preference("notepad_timestamps", True)
        workspace_notes = getattr(self, '_workspace_notes', None)
        if workspace_notes is not None:
            workspace_notes.set_font_size(self._get_preference("notepad_font_size", 12))
            workspace_notes.timestamps = self._notepad.timestamps
        companion = self._companion_notes_host()
        if companion is not None:
            companion.apply_preferences()
        self._dock_notepad()

    def _companion_notes_host(self):
        companion = getattr(self, "_companion_window", None)
        notes = getattr(self, "_notepad", None)
        if companion is not None and notes is not None:
            view = companion.view("notes")
            if notes.parentWidget() is view:
                return view
        return None

    def _return_companion_notepad(self):
        if getattr(self, "_notes_shutdown", False):
            return
        self._notepad.setParent(self)
        self._dock_notepad()
        self._sync_notepad_session()

    def apply_performance_settings(self):
        """Settings -> Storage & Performance -> Background work changed (BU182)."""
        self._apply_perf_readout()
        manager = getattr(self, 'session_manager', None)
        if manager is not None:
            manager.apply_performance_preferences()
            manager.check_compact_model()

    def _running_calendar_item(self):
        """The calendar event happening now, if the agenda cache has one."""
        try:
            from ...calendar_sync.agenda import NOW, build_agenda
            agenda = build_agenda(self._agenda_providers(), self._agenda_now(), 1, refresh=False)
        except Exception:  # noqa: BLE001 - naming falls back to the app name
            return None
        return next((item for day in agenda.days for item in day.items
                     if item.state == NOW and not item.all_day), None)

    def _start_calendar_recording(self, session_id):
        """Start the linked session with the same preferences as quick record."""
        active = self.session_manager.get_active_session()
        if active is not None and active.status in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED):
            if active.id != session_id:
                self._on_status_update('Stop the current session before starting another.', is_error=True)
                return False
        else:
            started = self._on_start_session(
                mode=default_processing_mode(self._read_preferences()),
                transcription_language=self._get_preference('transcription_language'),
                prepared_session_id=session_id,
            )
            if started is None:
                return False
        self._open_session_overview(session_id)
        return True

    def _on_capture_hotkey(self):
        """System-wide capture shortcut pressed (only held while live)."""
        if self._live_session_state() is None:
            return
        self._on_take_screenshot()

    def _sync_capture_hotkey(self, live: bool):
        """Hold the capture hotkey only while a session is recording or
        paused, so the key combination is free for other apps otherwise."""
        spec = SCREENSHOT.get("global_hotkey") or ""
        if not live or not spec:
            self._capture_hotkey.unregister()
            if self._capture_hotkey_fallback is not None:
                self._capture_hotkey_fallback.setEnabled(False)
            return
        if self._capture_hotkey.register(spec):
            if self._capture_hotkey_fallback is not None:
                self._capture_hotkey_fallback.setEnabled(False)
            return
        # Could not grab it system-wide: keep it working inside Chronicle.
        if self._capture_hotkey_failed_spec != spec:
            self._capture_hotkey_failed_spec = spec
            self._on_status_update(
                f"Screenshot shortcut {spec} is not available system-wide; "
                "it only works while Chronicle is focused.", is_error=True
            )
        if self._capture_hotkey_fallback is None:
            action = self._capture_hotkey_fallback = QAction(self)
            action.setShortcutContext(Qt.ApplicationShortcut)
            action.triggered.connect(self._on_capture_hotkey)
            self.addAction(action)
            companion = getattr(self, '_companion_window', None)
            if companion is not None:
                companion.addAction(action)
        self._capture_hotkey_fallback.setShortcut(QKeySequence(spec))
        self._capture_hotkey_fallback.setEnabled(True)

    def _init_companion(self):
        """Create the companion's bridge. It exists from launch, so it follows
        every session whether or not the companion window is open."""
        self._companion_window = None
        self._companion_bridge = CompanionBridge(
            self.session_manager,
            assistant_service=getattr(self, 'assistant_service', None),
            start=self._start_session_from_companion,
            stop=self._on_stop_session,
            open_main=self._raise_main_window,
            open_documents=self._open_companion_documents,
            get_pref=self._get_preference,
            set_pref=self._set_preference,
            parent=self,
        )
        self._companion_bridge.session_renamed.connect(self._on_companion_session_renamed)
        # Companion chats are stored conversations: list them in the chat log.
        self._companion_bridge.conversation_saved.connect(
            lambda _conv_id: self._load_past_conversations())
        self._companion_bridge.sync()
        # Present the companion after the start path files the session and dismisses its popover.
        self._companion_bridge.session_started.connect(
            self._on_companion_session_started, Qt.QueuedConnection)
        self._add_companion_entry()

    def _add_companion_entry(self):
        """"Open companion window" with Ctrl+Shift+K. The detach buttons on the
        Transcription and Assistant views open it too, so the title bar has no button."""
        self.open_companion_action = QAction('Open companion window', self)
        self.open_companion_action.setShortcut(QKeySequence('Ctrl+Shift+K'))
        self.open_companion_action.triggered.connect(lambda: self._open_companion())
        self.addAction(self.open_companion_action)

    def _on_companion_session_started(self, session_id: int, _name: str):
        if self._companion_bridge.active_session_id() != session_id:
            return
        keep_main = self._get_preference(SESSION_START_WINDOW_PREF) == 'main'
        if not keep_main:
            self.hide()
        window = self._open_companion()
        window.refresh_session_details()
        if keep_main:
            self._raise_main_window()

    def _open_companion(self, *, view=None):
        """Show the companion window (built on first use), in front."""
        window = getattr(self, '_companion_window', None)
        if window is None:
            window = self._companion_window = CompanionWindow(self._companion_bridge)
            window.closed.connect(self._on_companion_closed, Qt.QueuedConnection)
            fallback = getattr(self, '_capture_hotkey_fallback', None)
            if fallback is not None:
                window.addAction(fallback)
            if getattr(self, "_notepad", None) is not None:
                window.view("notes").share_notepad(self._notepad, self._return_companion_notepad)
        if view is not None:
            window.show_view(view)
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()
        return window

    def _init_chronicle_tray(self):
        from PySide6.QtWidgets import QSystemTrayIcon

        tray = getattr(self, '_notification_tray', None)
        if tray is not None or not QSystemTrayIcon.isSystemTrayAvailable():
            return tray
        tray = self._notification_tray = QSystemTrayIcon(self.windowIcon(), self)
        tray.setToolTip('Chronicle')
        menu = QMenu(self)
        menu.addAction('Open Chronicle', self._raise_main_window)
        menu.addAction('Open companion', lambda: self._open_companion())
        start = menu.addAction('Start session', self._companion_bridge.start_session)
        menu.aboutToShow.connect(lambda: start.setEnabled(not self._companion_bridge.is_live()))
        menu.addAction('Quit Chronicle', self._quit_chronicle)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self._raise_main_window() if reason == QSystemTrayIcon.Trigger else None)
        tray.messageClicked.connect(self._on_desktop_notification_clicked)
        tray.show()
        return tray

    def _show_desktop_notification(self, title: str, message: str, on_click=None,
                                   timeout_ms: int = 10_000) -> bool:
        """Show an OS notification through the tray icon. Clicking it raises
        Chronicle and runs ``on_click``. Returns False when the system has no
        tray, so callers can fall back to an in-window message."""
        from PySide6.QtWidgets import QSystemTrayIcon

        tray = self._init_chronicle_tray()
        if tray is None or not tray.supportsMessages():
            return False
        self._desktop_notification_action = on_click
        QApplication.alert(self)
        tray.showMessage(title, message, QSystemTrayIcon.Information, timeout_ms)
        return True

    def _on_desktop_notification_clicked(self):
        action = getattr(self, '_desktop_notification_action', None)
        self._desktop_notification_action = None
        self._raise_main_window()
        if action is not None:
            action()

    def _on_companion_closed(self):
        tray = getattr(self, '_notification_tray', None)
        if (self.isVisible() or self._companion_window.isVisible()
                or (tray is not None and tray.isVisible())):
            return
        if self._companion_bridge.is_live():
            self._raise_main_window()
        else:
            self._quit_chronicle()

    def _start_session_from_companion(self, name: str):
        """Start like the Start pop-up would, with its defaults and no pop-up."""
        self._on_start_session(name, (), default_processing_mode(self._read_preferences()),
                               self._get_preference('transcription_language'))
        self._file_new_session(self._new_session_folder_id())

    def _on_companion_session_renamed(self, session_id: int, name: str):
        if getattr(self, 'session_name_input', None) is not None:
            self.session_name_input.setText(name)
        if (getattr(self, '_selected_session_id', None) == session_id
                and getattr(self, '_search_input_shows_session', False)):
            self.session_search_input.setText(name)
        self._refresh_session_completer()

    def _feed_companion(self, result: dict):
        bridge = getattr(self, '_companion_bridge', None)
        if bridge is not None:
            bridge.feed_live_result(result)

    def _sync_companion(self):
        bridge = getattr(self, '_companion_bridge', None)
        if bridge is not None:
            bridge.sync()

    def _set_companion_on_top(self, on_top: bool):
        """Settings > General > Companion window: keep on top."""
        self._set_preference(COMPANION_ON_TOP_PREF, bool(on_top))
        window = getattr(self, '_companion_window', None)
        if window is not None:
            window.set_on_top(on_top)

    def _close_companion(self):
        window = getattr(self, '_companion_window', None)
        if window is not None:
            window.close_quietly()

    def _open_settings_dialog(self):
        """Open the Settings pop-up (BU128); focus it if it is already open."""
        self.open_settings()

    def open_settings(self, page: str = None):
        """Open (or focus) Settings, optionally on ``page`` - e.g. "Calendar" (BU131)."""
        if self._settings_dialog is not None:
            if page:
                self._settings_dialog.select_page(page)
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dialog = SpeakerSettingsDialog(self)
        if page:
            dialog.select_page(page)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog.finished.connect(self._on_settings_dialog_closed)
        self._settings_dialog = dialog
        dialog.open()

    def _on_settings_dialog_closed(self, _result=None):
        self._settings_dialog = None

    def _apply_saved_settings(self, prefs, changes):
        """Refresh runtime state after Settings has written the draft."""
        for key, action in (
            ("enable_live_transcription", self.live_transcription_action),
            ("auto_summary_after_stop", self.auto_summary_action),
            ("show_app_logs", self.show_app_logs_action),
        ):
            if key in changes:
                action.setChecked(prefs[key])
        if "auto_summary_after_stop" in changes:
            SESSION["auto_summary_after_stop"] = prefs["auto_summary_after_stop"]
        if "show_app_logs" in changes:
            self._apply_app_logs_visibility(prefs["show_app_logs"])
        if changes.keys() & {"home_display_name", "home_greeting"}:
            self._refresh_home_greeting()
        if "session_playback_speed" in changes:
            for player in self._playback_views():
                if player is not None:
                    player.set_default_speed(prefs["session_playback_speed"])
        if "reduced_motion" in changes:
            theme.set_reduced_motion(prefs["reduced_motion"])
        if "companion_on_top" in changes and self._companion_window is not None:
            self._companion_window.set_on_top(prefs["companion_on_top"])
        if changes.keys() & {"vad_threshold", "vad_aggressiveness"}:
            self._apply_vad_settings(prefs.get("vad_threshold", self._vad_threshold),
                                     prefs.get("vad_aggressiveness", self._vad_aggressiveness))
        if changes.keys() & {"ai_provider", "ai_base_urls", "ai_models", "ai_task_models",
                             "ai_temperature", "assistant_custom_instructions"}:
            apply_ai_preferences(prefs)
        if "selected_model" in changes:
            self._restore_selected_model(prefs)
        from ...assistant import answer_modes
        if changes.keys() & {answer_modes.MODES_PREF, answer_modes.DEFAULT_PREF, answer_modes.AUTO_PREF}:
            self._register_answer_modes()
            for combo in (getattr(self, "agent_combo", None), getattr(self, "_detached_agent_combo", None)):
                if combo is not None:
                    self._fill_answer_mode_combo(combo)
        if any(key.startswith("notepad_") for key in changes):
            self._apply_notepad_preferences()
            self._sync_notes_shortcut(self._is_recording)
        if "sessions_explorer_layout" in changes:
            self.sessions_explorer.set_layout(prefs["sessions_explorer_layout"], persist=False)
        elif "show_tags_on_cards" in changes:
            self.sessions_explorer.reload()
        if "show_tags_on_cards" in changes and self._all_sessions_dialog is not None:
            self._refresh_all_sessions_window(self._all_sessions_dialog)
        if changes.keys() & {"transcription_threads", "lower_priority_during_meetings",
                             "model_idle_unload_minutes", "compact_model", "use_gpu",
                             "show_performance_readout", "transcription_precision"}:
            self.apply_performance_settings()
        from ...storage import retention
        if retention.PREFERENCE in changes and self.session_manager is not None:
            self.session_manager.queue_audio_retention()

    def saved_theme(self) -> str:
        """The UI theme stored in preferences - what the next start will use."""
        return theme.read_preference(self._read_preferences())

    def _save_theme(self, name: str):
        """Store the UI theme for the next start (BU129)."""
        name = theme.normalize(name)
        self._update_preferences({theme.PREF_KEY: name})
        label = theme.THEMES[name][0]
        if name == theme.active():
            self._on_status_update(f"Theme: {label}")
        else:
            self._on_status_update(f"Theme: {label} (applies after a restart)")

    def _restore_vad_settings(self, prefs):
        for key, default, minimum, maximum in (
            ("vad_threshold", 30, 5, 100),
            ("vad_aggressiveness", 2, 0, 3),
        ):
            value = prefs.get(key, default)
            setattr(self, "_" + key, value if type(value) is int and minimum <= value <= maximum else default)
        if self.session_manager is not None:
            self.session_manager.vad_threshold = self._vad_threshold / 100
            self.session_manager.vad_aggressiveness = self._vad_aggressiveness

    def _apply_vad_settings(self, threshold: int, aggressiveness: int):
        """Use new VAD settings from the next recorded chunk on."""
        self._vad_threshold = threshold
        self._vad_aggressiveness = aggressiveness
        if self.session_manager:
            self.session_manager.vad_threshold = threshold / 100.0
            self.session_manager.vad_aggressiveness = aggressiveness
        self._on_status_update(f'VAD settings updated: {threshold}% threshold, Mode {aggressiveness}')

    def _apply_selected_model(self, model_id: str):
        """Switch the summary/assistant model and remember it (BU119)."""
        if set_selected_model(model_id):
            self._update_preferences({'selected_model': model_id})
            self._on_status_update(f'Model changed to: {model_id}')

    def _open_study(self, session_id=None, folder_id=None):
        """Study mode (BU199) for a lecture or a course folder; non-modal."""
        dialog = StudyDialog(self.session_manager.db, session_id=session_id, folder_id=folder_id,
                             prefs=self._read_preferences(),
                             on_open_session=self._select_session_by_id,
                             on_open_screenshot=self._open_screenshot_reference, parent=self)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        self._present_window(dialog)
        return dialog

    def _study_folder(self, parent):
        """Pick a folder (course folders first) and open Study mode for it (BU199)."""
        folders = sorted(self._list_folders(), key=lambda f: (f.get('kind') != 'course',
                                                              (f.get('name') or '').lower()))
        if not folders:
            QMessageBox.information(parent, "Study Folder",
                                    "Create a folder for your course first, then move its lectures into it.")
            return
        labels = [folder_label(folder) for folder in folders]
        label, accepted = QInputDialog.getItem(parent, "Study Folder", "Folder", labels, 0, False)
        if accepted:
            self._open_study(folder_id=folders[labels.index(label)]["id"])

    def _open_companion_documents(self, session_id, session_name, parent):
        documents = SessionDocumentsDialog(
            self.session_manager.db, session_id, session_name,
            self._run_document_job, parent)
        # Keep recording, notes and chat usable while extraction runs. Retain the
        # dialog until app shutdown so pending job callbacks cannot hit deleted Qt objects.
        documents.setWindowModality(Qt.NonModal)
        documents._embedded = True
        documents.documents_changed.connect(self.documents_changed)
        documents.show()
        documents._pick_files()
        return documents
