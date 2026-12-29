"""MainWindow notes methods, moved verbatim from src/app/window.py (BU272)."""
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
QMessageBox = WindowName("QMessageBox")
QDialog = WindowName("QDialog")


class NotesMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _open_screenshot_viewer(self, session_id: int, session_name: str,
                                focus_screenshot_id: Optional[int] = None):
        """Open the screenshot viewer for a session (BU109).

        Every screenshot entry point goes through here. The viewer is
        non-modal - the main window stays usable while a session records -
        and there is one per session: asking again brings it to the front
        (BU110).
        """
        try:
            viewer = self._screenshot_viewers.get(session_id)
            if viewer is not None:
                if focus_screenshot_id is not None:
                    viewer.focus_screenshot(focus_screenshot_id)
                self._present_window(viewer)
                return

            viewer = ScreenshotViewer(
                self.session_manager.db,
                session_id,
                session_name,
                parent=self,
                focus_screenshot_id=focus_screenshot_id,
                on_status=self._on_status_update,
            )
            viewer.setAttribute(Qt.WA_DeleteOnClose, True)
            viewer.destroyed.connect(
                lambda _=None, sid=session_id: self._screenshot_viewers.pop(sid, None)
            )
            self._screenshot_viewers[session_id] = viewer
            self._present_window(viewer)
        except Exception as e:
            logger.error(f"Failed to show screenshots: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            QMessageBox.critical(self, 'Error', f"Failed to load screenshots: {str(e)}")

    def _show_screenshots_by_session_id(self, session_id: int, session_name: str):
        """Show the screenshots of a session, or say it has none. The live
        session always opens, so new captures show up as they are taken."""
        try:
            has_screenshots = bool(self.session_manager.db.get_screenshots(session_id))
        except Exception:
            has_screenshots = True  # let the viewer report the failure
        live = self._live_session_state()
        if not has_screenshots and not (live and live[0] == session_id):
            QMessageBox.information(
                self,
                'No Screenshots',
                f"Session '{session_name}' does not have any screenshots."
            )
            return
        self._open_screenshot_viewer(session_id, session_name)

    def _show_session_screenshots(self, row):
        """Show the screenshots of the session in a session-list row."""
        session_id = self.sessions_list.item(row, 0).data(Qt.UserRole)
        session_name = self.sessions_list.item(row, 0).text()
        if session_id is None:
            return
        self._show_screenshots_by_session_id(session_id, session_name)

    def _open_screenshot_reference(self, screenshot_id: int):
        """Open the viewer on a screenshot the assistant pointed to (BU109)."""
        db = self.session_manager.db
        try:
            row = db.get_screenshot(screenshot_id)
        except Exception:
            self._on_status_update(
                f"Screenshot #{screenshot_id} no longer exists", is_error=True
            )
            return
        session_id = row['session_id']
        session = db.get_session(session_id) or {}
        self._open_screenshot_viewer(
            session_id,
            session.get('name') or f"Session {session_id}",
            focus_screenshot_id=screenshot_id,
        )

    def _dock_notepad(self, position=None):
        notes = getattr(self, "_notepad", None)
        if notes is None or self._companion_notes_host() is not None:
            return
        if hasattr(self, "dock_workspace"):
            notes.hide()
            return
        tabs = self._notes_tabs
        position = position or self._get_preference("notepad_position", "tab")
        splitter = tabs.parentWidget()
        if position == "tab" and tabs.indexOf(notes) >= 0:
            return
        if position == "side" and splitter.indexOf(notes) >= 0:
            return
        if position == "detached" and self._notes_dialog and notes.parentWidget() is self._notes_dialog:
            return
        notes.hide()
        previous_tabs = getattr(self, "_notes_host", None)
        if previous_tabs and previous_tabs.indexOf(notes) >= 0:
            previous_tabs.removeTab(previous_tabs.indexOf(notes))
        self._notes_host = tabs
        if position == "detached":
            self._put_notes_in_dialog()
            return
        if self._notes_dialog:
            self._notes_dialog.hide()
        if position == "side":
            splitter.addWidget(notes)
            splitter.setSizes([1, 1])
            notes.show()
        else:
            tabs.addTab(notes, "Notes")

    def _put_notes_in_dialog(self):
        if self._notes_dialog is None:
            self._notes_dialog = QDialog(self)
            self._notes_dialog.setWindowTitle("Session notes")
            self._notes_dialog.resize(470, 420)
            QVBoxLayout(self._notes_dialog)
        self._notes_dialog.layout().addWidget(self._notepad)
        self._notepad.show()

    def _sync_notepad_session(self):
        notes = getattr(self, "_notepad", None)
        if notes is None:
            return
        session_id = self._current_display_session_id()
        if self._companion_notes_host() is None:
            notes.set_session(session_id)

    def _open_notes(self):
        if hasattr(self, 'dock_workspace'):
            if self._scoped_session_id() is not None:
                self.dock_workspace.arrange('Notes', 'right', False)
                self._workspace_notes.focus_editor()
            return
        companion = self._companion_notes_host()
        if companion is not None:
            companion.focus_notes()
            return
        if self._notepad is None or self._current_display_session_id() is None:
            return
        self._sync_notepad_session()
        # The Notes tab sits in the right wing, which is hidden below full
        # size: open the notes in their own window then (BU237).
        position = self._get_preference("notepad_position", "tab")
        if position != "detached" and not self._is_full_size():
            position = "detached"
        self._dock_notepad(position)
        notes = self._notepad
        tabs = self._notes_tabs
        if position == "detached":
            target = self._notes_dialog
        else:
            if tabs.indexOf(notes) >= 0:
                tabs.setCurrentWidget(notes)
            target = tabs.window()
        if target.isMinimized():
            target.showNormal()
        else:
            target.show()
        target.raise_()
        target.activateWindow()
        notes.focus_editor()

    def _focus_live_notes(self):
        companion = self._companion_notes_host()
        if companion is not None and companion.focus_notes():
            return
        active = self.session_manager.get_active_session() if self.session_manager else None
        if active is None or active.status != Session.STATUS_ACTIVE:
            return
        if self._current_display_session_id() != active.id:
            self._switch_scope_to_specific(active.id, active.name)
        self._open_notes()

    def _sync_notes_shortcut(self, recording):
        spec = self._get_preference("notepad_hotkey", DEFAULT_HOTKEY) if recording else ""
        if spec == self._notes_hotkey_state:
            return
        self._notes_hotkey_state = spec
        self._notes_global_hotkey.unregister()
        use_fallback = bool(spec and not self._notes_global_hotkey.register(spec))
        self._notes_shortcut.setKey(QKeySequence(spec))
        self._notes_shortcut.setEnabled(use_fallback)
        if use_fallback:
            self._on_status_update("Notes shortcut is available while Chronicle has focus.")

    def _attach_start_documents(self, session, documents) -> int:
        """Store the popover's documents on the new session; returns how many."""
        if session is None or not documents:
            return 0
        attached = 0
        for doc in documents:
            try:
                self.session_manager.db.add_session_document(
                    session.id, doc.name, doc.file_type, doc.file_bytes, doc.text)
                attached += 1
            except Exception as e:  # noqa: BLE001 - one bad file never stops the others
                logger.warning("Could not attach %s: %s", doc.name, e)
                self._on_status_update(f"Could not attach {doc.name}: {e}", is_error=True)
        if attached:
            self.documents_changed.emit(session.id)
        return attached

    def _on_take_screenshot(self):
        """Handle take screenshot button click."""
        if self._capture_in_progress:
            return
        self._capture_in_progress = True
        try:
            # Open screenshot viewers would end up inside the capture (BU110).
            self._viewers_hidden_for_capture = [
                v for v in self._screenshot_viewers.values() if v.isVisible()
            ]
            for viewer in self._viewers_hidden_for_capture:
                viewer.hide()

            # Minimizar la ventana antes de tomar la captura
            self.showMinimized()

            # Esperar a que la ventana se minimice completamente antes de mostrar el dialog
            # Usar QTimer.singleShot para dar tiempo al sistema de minimizar
            QTimer.singleShot(300, self._execute_screenshot_capture)

        except Exception as e:
            # Asegurar que la ventana se restaure en caso de error
            self.showNormal()
            self.activateWindow()
            self.raise_()
            self._finish_capture()

            logger.error(f"Failed to take screenshot: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            self._on_status_update(f'Failed to take screenshot: {str(e)}', is_error=True)
            QMessageBox.critical(self, 'Error', f'Failed to take screenshot: {str(e)}')

    def _execute_screenshot_capture(self):
        """Execute the screenshot capture after window is minimized."""
        try:
            # Capture screenshot via session manager (interactive region selection)
            screenshot_path = self.session_manager.capture_interactive_region()

            # Restaurar la ventana
            self.showNormal()
            self.activateWindow()
            self.raise_()
            self._finish_capture()

            if screenshot_path:
                self._on_status_update('Screenshot Taken')
                self._notify_screenshot_added()
            else:
                self._on_status_update('Screenshot cancelled', is_error=False)

        except Exception as e:
            # Asegurar que la ventana se restaure en caso de error
            self.showNormal()
            self.activateWindow()
            self.raise_()
            self._finish_capture()

            logger.error(f"Failed to take screenshot: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            self._on_status_update(f'Failed to take screenshot: {str(e)}', is_error=True)
            QMessageBox.critical(self, 'Error', f'Failed to take screenshot: {str(e)}')

    def _on_note_screenshot_saved(self, session_id: int):
        """A screenshot taken from Notes joins that session's open viewer."""
        viewer = self._screenshot_viewers.get(session_id)
        if viewer is not None:
            viewer.refresh_after_capture()

    def _notify_screenshot_added(self):
        """Refresh the live session's open viewer after a new screenshot."""
        live = self._live_session_state()
        viewer = self._screenshot_viewers.get(live[0]) if live else None
        if viewer is not None:
            viewer.refresh_after_capture()

    def _on_view_screenshots_icon_clicked(self):
        """Handle view screenshots icon button click - uses selected session."""
        # Delegate to the complete handler
        self._on_view_screenshots()

    def _on_view_screenshots(self):
        """Handle view screenshots button click."""
        try:
            session_id = None
            session_name = None

            # First check for selected session (scope)
            if self._selected_session_id:
                session_id = self._selected_session_id
                # Get session name from database
                sessions = self.session_manager.db.list_sessions()
                for s in sessions:
                    if s['id'] == session_id:
                        session_name = s['name']
                        break
            # Then check if there's an active session
            elif not session_id:
                active_session = self.session_manager.get_active_session()
                if active_session:
                    session_id = active_session.id
                    session_name = active_session.name
            
            # Fall back to most recent session
            if not session_id:
                sessions = self.session_manager.db.list_sessions()
                if sessions:
                    session_id = sessions[0]['id']
                    session_name = sessions[0]['name']

            if not session_id:
                QMessageBox.information(
                    self,
                    'No Sessions',
                    'There are no sessions to view screenshots for.'
                )
                return

            # Use the complete screenshots window with context generator
            self._show_screenshots_by_session_id(session_id, session_name)
            
        except Exception as e:
            logger.error(f"Failed to view screenshots: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            QMessageBox.critical(
                self,
                'Error',
                f'Failed to view screenshots: {str(e)}'
            )

    def _add_document_badge_to_conversation(self, names):
        """Right under the answer bubble: "From: syllabus.pdf". Rebuilt from
        the stored ``Documents used:`` line when a conversation is reopened."""
        names = [n for n in names if n]
        if not names:
            return
        if hasattr(self, '_answer_layout') and self._answer_layout:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(PixelDocumentBadge(names), 0, Qt.AlignLeft)
            row_layout.addStretch(1)
            self._answer_layout.insertWidget(self._answer_layout.count() - 1, row)
            self._scroll_answer_to_bottom()

        if hasattr(self, '_detached_answer_layout') and self._detached_answer_layout:
            label = QLabel("From: " + ", ".join(names))
            label.setToolTip("Documents this answer used: " + ", ".join(names))
            self._detached_answer_layout.insertWidget(
                self._detached_answer_layout.count() - 1, label)

    def _stored_document_names(self, conversation_id, ids):
        """Names for the ids a stored answer cites; a removed one is marked."""
        try:
            session_id = self.session_manager.db.get_conversation(conversation_id).get('session_id')
            current = {d['id']: d['name'] for d in
                       self.session_manager.db.list_session_documents(session_id)} if session_id else {}
        except Exception:
            current = {}
        return [current.get(i, REMOVED_DOCUMENT_LABEL) for i in ids]

    def _drop_repeat_screenshot_pointer(self, answer_text, screenshot_ids):
        """Once a chat has pointed at a screenshot, later answers lose their
        "might be contained in the screenshot" line (and get no button)."""
        if not screenshot_ids or not self._screenshot_refs_shown:
            return answer_text
        stripped, _ = parse_screenshot_refs(answer_text, ())
        return stripped

    def _add_screenshot_refs_to_conversation(self, screenshot_ids):
        """Under the answer bubble, one button per screenshot the assistant
        pointed to; each opens the viewer on it. Transient UI, like the scope
        prompt - not rebuilt when a conversation is reloaded. Only the first
        answer in a chat that cites screenshots gets the buttons."""
        if self._screenshot_refs_shown:
            return
        self._screenshot_refs_shown = True
        ids = list(screenshot_ids)
        if hasattr(self, '_answer_layout') and self._answer_layout:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(theme.px('sm', 6))
            for screenshot_id in ids:
                button = pixel_mini_button(
                    f"View screenshot #{screenshot_id}",
                    "Open this screenshot in the viewer",
                    width=190, height=32,
                )
                button.clicked.connect(
                    lambda _=False, sid=screenshot_id: self._open_screenshot_reference(sid)
                )
                row_layout.addWidget(button, 0, Qt.AlignLeft)
            row_layout.addStretch(1)
            self._answer_layout.insertWidget(self._answer_layout.count() - 1, row)
            self._scroll_answer_to_bottom()

        if hasattr(self, '_detached_answer_layout') and self._detached_answer_layout:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            for screenshot_id in ids:
                button = QPushButton(f"View screenshot #{screenshot_id}")
                button.clicked.connect(
                    lambda _=False, sid=screenshot_id: self._open_screenshot_reference(sid)
                )
                row_layout.addWidget(button, 0, Qt.AlignLeft)
            row_layout.addStretch(1)
            self._detached_answer_layout.insertWidget(
                self._detached_answer_layout.count() - 1, row
            )

    def _update_documents_chip(self, *_args):
        """Show "N documents" only for a Specific Session that has some (BU150)."""
        chip = getattr(self, '_documents_chip', None)
        if chip is None:
            return
        count = 0
        try:
            session_id = self._scoped_session_id()
            if session_id is not None:
                count = self.session_manager.db.count_session_documents(session_id)
        except Exception as e:
            logger.error(f"Failed to update documents indicator: {e}")
        chip.set_count(count)

    def _open_scoped_session_documents(self):
        session_id = self._scoped_session_id()
        if session_id is not None:
            self._open_session_documents(
                session_id, self._session_name_for_id(session_id) or "Session", self)

    def _run_document_job(self, fn, on_done):
        """Run ``fn`` on the job thread; ``on_done(result, error)`` on the UI thread."""
        self.session_manager.submit_job(
            'read document', fn,
            lambda result, error: self._post_to_ui(lambda: on_done(result, error)))

    def _open_action_items(self, session_id: Optional[int], session_name: str,
                           parent: Optional[QWidget] = None):
        """Open the action items list of a session, or the open items of all (BU198)."""
        items = ActionItemsDialog(
            self.session_manager.db, self, self._run_document_job, session_id, session_name,
            parent or self)
        items.setAttribute(Qt.WA_DeleteOnClose, True)
        items.open()
        return items

    def _open_session_documents(self, session_id: int, session_name: str,
                                parent: Optional[QWidget] = None):
        """Open the Documents pop-up of a session (BU148)."""
        documents = SessionDocumentsDialog(
            self.session_manager.db, session_id, session_name,
            self._run_document_job, parent or self)
        documents.setAttribute(Qt.WA_DeleteOnClose, True)
        documents.documents_changed.connect(self.documents_changed)
        if self._all_sessions_dialog is not None:
            documents.documents_changed.connect(
                lambda _sid: self._refresh_all_sessions_window(self._all_sessions_dialog))
        documents.open()
        return documents
