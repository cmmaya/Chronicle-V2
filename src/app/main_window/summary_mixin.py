"""MainWindow summary methods, moved verbatim from src/app/window.py (BU272)."""
from ..theme import PALETTE as _C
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

from ..window import build_summary_section, regenerate_error_text  # defined in window.py before the mixins load

logger = logging.getLogger("src.app.window")

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QDialog = WindowName("QDialog")


class SummaryMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _add_summary_template_controls(self, layout, dialog, session_id, made_with, refresh):
        """Template dropdown, Regenerate and Previous version (BU234).

        ``made_with`` is the template that made the shown summary (None when
        it was deleted). ``refresh()`` re-renders the summary in place and
        returns the template that made the summary now shown.
        """
        from shiboken6 import isValid

        db = self.session_manager.db
        row = QHBoxLayout()
        label = QLabel("&Template")
        label.setStyleSheet(f"QLabel {{ color: {_C.AMBER_150_C}; background: transparent; }}")
        combo = QComboBox()
        combo.setToolTip("The template that made this summary is selected. Pick another and click "
                         "Regenerate to rewrite the summary with it.")
        label.setBuddy(combo)
        fill_template_combo(combo, db.list_templates(),
                            (made_with or db.resolve_summary_template(session_id))["id"])
        regenerate = QPushButton("Regenerate")
        regenerate.setToolTip("Send this session transcript to your configured AI model. "
                              "The current summary stays until the new one is ready.")
        row.addWidget(label)
        row.addWidget(combo, 1)
        row.addWidget(regenerate)
        layout.addLayout(row)

        status_row = QHBoxLayout()
        status = QLabel()
        status.setWordWrap(True)
        status.setStyleSheet(f"QLabel {{ color: {_C.AMBER_150_B}; background: transparent; }}")
        status.hide()
        previous = QLabel(f'<a href="#previous" style="color:{_C.AMBER_150_C};">Previous version</a>')
        previous.setTextFormat(Qt.RichText)
        previous.setToolTip("Show the summary from before the last Regenerate. "
                            "The one shown now is kept, so you can switch back.")
        previous.setVisible(db.get_previous_summary(session_id) is not None)
        status_row.addWidget(status, 1)
        status_row.addWidget(previous, 0, Qt.AlignRight)
        layout.addLayout(status_row)

        def show_status(text):
            status.setText(text)
            status.setVisible(bool(text))

        def set_busy(busy):
            combo.setEnabled(not busy)
            regenerate.setEnabled(not busy)
            previous.setEnabled(not busy)
            regenerate.setText("Generating…" if busy else "Regenerate")

        def show_made_with(template):
            if template is not None:
                combo.setCurrentIndex(max(0, combo.findData(template["id"])))

        def done(result, error):
            def apply():
                if not isValid(dialog) or not dialog.isVisible():
                    return
                set_busy(False)
                if error is not None:
                    show_status(regenerate_error_text(error))
                    return
                show_status("")
                show_made_with(refresh())
                previous.show()
            self._post_to_ui(apply)

        def start():
            template_id = combo.currentData()
            set_busy(True)
            show_status("Generating… the summary below stays until the new one is ready.")
            try:
                self.session_manager.submit_job(
                    f"regenerate summary for session {session_id}",
                    lambda: self.session_manager.summarize_with_template(session_id, template_id),
                    done,
                )
            except Exception as error:
                done(None, error)

        def swap(_link=None):
            try:
                db.swap_previous_summary(session_id)
            except Exception as error:  # noqa: BLE001 - shown as one line
                logger.warning(f"Could not switch summary versions: {error}")
                show_status("Could not switch to the previous version. Close the summary and try again.")
                return
            show_status("")
            show_made_with(refresh())
            try:
                from ...rag.indexer import index_session_content
                self.session_manager.submit_job(
                    f"index summary for session {session_id}",
                    lambda: index_session_content(db, session_id), lambda *_: None)
            except Exception as error:  # noqa: BLE001 - search catches up on the next index
                logger.warning(f"Could not re-index the summary: {error}")

        regenerate.clicked.connect(start)
        previous.linkActivated.connect(swap)

    @staticmethod
    def _summary_view_data(db, summary):
        """``(made with name, template or None, [(title, body, kind), ...])``
        for a stored summary. Sections render by kind (BU231): the template's
        sections, kept with the summary, decide where due-date cards go."""
        content = summary.get('content', '')
        summary_type = summary.get('summary_type') or 'full'
        if not summary_type.startswith('template:'):
            template = next((row for row in db.list_templates() if row['builtin'] == summary_type), None)
            name = template['name'] if template else summary_type
            return name, template, [(title, body, None) for title, body in parse_summary_sections(content)]
        template = db.get_template(int(summary_type.partition(':')[2]))
        if template is not None:
            name = template['name']
        else:
            name = f"{summary.get('template_name') or 'Template'} (deleted)"
        if summary.get('template_sections'):
            sections = load_sections(summary['template_sections'])
        elif template is not None and not template['builtin']:
            sections = load_sections(template['sections'])
        elif template is None:
            return name, None, [(title, body, None) for title, body in parse_custom_summary(content)]
        else:
            return name, template, [(title, body, None) for title, body in parse_summary_sections(content)]
        return name, template, parse_template_summary(content, sections)

    def _open_summary_window(self, session_id: int, session_name: str) -> bool:
        """Open the summary for a session as a collapsible, scalable view (BU100).

        Every entry point into the summary window goes through here. Returns
        False (after informing the user) when the session has no summary.

        Non-modal and one per session (see _present_window), so it never
        blocks an open screenshot viewer.
        """
        existing = self._summary_windows.get(session_id)
        if existing is not None:
            self._present_window(existing)
            return True
        try:
            db = self.session_manager.db
            summary = db.current_summary(session_id)

            if summary is None:
                QMessageBox.information(
                    self,
                    'No Summary',
                    f"Session '{session_name}' does not have a summary yet.\n\n"
                    "Please transcribe and summarize the session first."
                )
                return False

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Summary - {session_name}")
            dialog.setStyleSheet(f"QDialog {{ background: {_C.BLUE_750_A}; }}")
            dialog.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
            dialog.setSizeGripEnabled(True)
            # Floor is set by the bottom control row, which keeps a fixed size
            # at every text scale.
            dialog.setMinimumSize(560, 400)
            dialog.resize(getattr(self, '_summary_window_size', None) or QSize(780, 660))

            outer = QVBoxLayout(dialog)
            outer.setContentsMargins(0, 0, 0, 0)
            panel = PixelPanel()
            outer.addWidget(panel)

            layout = QVBoxLayout(panel)
            layout.setContentsMargins(16, theme.px('md', 14), 16, theme.px('md', 14))
            layout.setSpacing(theme.px('sm', 10))

            # Title row: heading on the left, text-scale stepper on the right.
            title_row = QHBoxLayout()
            title_row.setSpacing(8)
            title_row.addWidget(PixelSectionTitle("SESSION SUMMARY"), 1)
            zoom_out_button = pixel_mini_button("A-", "Smaller text (Ctrl+-)")
            zoom_label = QLabel("100%")
            zoom_label.setAlignment(Qt.AlignCenter)
            zoom_label.setFixedWidth(56)
            zoom_label.setStyleSheet(f"QLabel {{ color: {_C.BLUE_300}; background: transparent; }}")
            zoom_in_button = pixel_mini_button("A+", "Larger text (Ctrl++)")
            title_row.addWidget(zoom_out_button, 0)
            title_row.addWidget(zoom_label, 0)
            title_row.addWidget(zoom_in_button, 0)
            layout.addLayout(title_row)

            name_label = QLabel(session_name)
            name_label.setWordWrap(True)
            name_label.setStyleSheet(f"QLabel {{ color: {_C.AMBER_150_C}; background: transparent; }}")
            layout.addWidget(name_label)

            def meta_text(summary, made_with):
                bits = [f"Made with: {made_with}", f"Model: {summary.get('model_used') or 'unknown'}"]
                if summary.get('created_at'):
                    bits.append(datetime.fromtimestamp(summary['created_at']).strftime('%Y-%m-%d %H:%M'))
                return "   ·   ".join(bits)

            made_with, applied, _ = self._summary_view_data(db, summary)
            meta_label = QLabel(meta_text(summary, made_with))
            meta_label.setWordWrap(True)
            meta_label.setStyleSheet(f"QLabel {{ color: {_C.BLUE_300}; background: transparent; }}")
            layout.addWidget(meta_label)

            # Scrolling column of collapsible sections, re-rendered in place
            # after Regenerate or Previous version (BU234).
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            container = QWidget()
            container_layout = QVBoxLayout(container)
            container_layout.setContentsMargins(0, 0, theme.px('sm', 6), 0)
            container_layout.setSpacing(theme.px('md', 12))

            def link_for(fingerprint):
                try:
                    return db.get_calendar_link(session_id, fingerprint)
                except Exception as e:  # noqa: BLE001 - the card just shows "Send"
                    logger.warning(f"Could not read calendar link: {e}")
                    return None

            # "Event created ... Open" after a due date is sent (BU133).
            calendar_status = QLabel()
            calendar_status.setTextFormat(Qt.RichText)
            calendar_status.setOpenExternalLinks(True)
            calendar_status.setWordWrap(True)
            calendar_status.setStyleSheet(f"QLabel {{ color: {_C.AMBER_150_B}; background: transparent; }}")
            calendar_status.hide()

            def show_created(link):
                import html
                text = "Event created in Google Calendar."
                href = (link or {}).get('html_link')
                if href:
                    text += (f' <a href="{html.escape(href, quote=True)}"'
                             f' style="color:{_C.AMBER_150_C};">Open</a>')
                calendar_status.setText(theme.remap(text))
                calendar_status.show()

            sections = []
            due_senders = []

            def render():
                shown = db.current_summary(session_id)
                made_with, template, sections_data = self._summary_view_data(db, shown)
                meta_label.setText(meta_text(shown, made_with))
                while container_layout.count():
                    widget = container_layout.takeAt(0).widget()
                    if widget is not None:
                        widget.deleteLater()
                sections.clear()
                for title, body, kind in sections_data:
                    section, due_cards = build_summary_section(title, body, link_for, kind)
                    if due_cards and not due_senders:
                        session_row = db.get_session(session_id) or {}
                        started = session_row.get('start_time')
                        due_senders.append(DueDateSender(
                            self, db, session_id, session_name,
                            datetime.fromtimestamp(started).date() if started else None,
                            dialog,
                        ))
                        due_senders[0].event_created.connect(show_created)
                    for card in due_cards:
                        due_senders[0].attach(card)
                    sections.append(section)
                    container_layout.addWidget(section)
                if not sections:
                    empty_label = QLabel("This summary is empty.")
                    empty_label.setAlignment(Qt.AlignCenter)
                    empty_label.setStyleSheet(f"QLabel {{ color: {_C.BLUE_300}; background: transparent; }}")
                    container_layout.addWidget(empty_label)
                container_layout.addStretch(1)
                scale = self.SUMMARY_SCALES[getattr(self, '_summary_scale_index', 1)]
                for section in sections:
                    section.set_scale(scale)
                return template

            self._add_summary_template_controls(layout, dialog, session_id, applied, render)
            render()
            scroll.setWidget(container)
            layout.addWidget(scroll, 1)
            layout.addWidget(calendar_status)

            # Bottom bar: deploy / undeploy everything, then close.
            bottom_row = QHBoxLayout()
            bottom_row.setSpacing(8)
            expand_button = pixel_mini_button("Expand all", width=150, height=42)
            collapse_button = pixel_mini_button("Collapse all", width=150, height=42)
            expand_button.clicked.connect(
                lambda: [s.set_expanded(True) for s in sections]
            )
            collapse_button.clicked.connect(
                lambda: [s.set_expanded(False) for s in sections]
            )
            bottom_row.addWidget(expand_button, 0)
            bottom_row.addWidget(collapse_button, 0)
            items_button = pixel_mini_button("Action items", width=150, height=42)
            items_button.setToolTip("Tasks, owners and due dates found in this session")
            items_button.clicked.connect(
                lambda: self._open_action_items(session_id, session_name, dialog))
            bottom_row.addWidget(items_button, 0)
            bottom_row.addStretch(1)
            close_button = PixelButton("Close")
            close_button.setFixedWidth(120)
            close_button.clicked.connect(dialog.close)
            bottom_row.addWidget(close_button, 0)
            layout.addLayout(bottom_row)

            # Text scale, kept for the rest of the app session so the user sets
            # their comfortable size once.
            scale_index = getattr(self, '_summary_scale_index', 1)

            def apply_scale(index):
                self._summary_scale_index = index
                scale = self.SUMMARY_SCALES[index]
                for section in sections:
                    section.set_scale(scale)
                # Sizes must come from each widget's own stylesheet: the
                # app-wide QSS sets a font-size for QWidget, which beats setFont.
                name_label.setStyleSheet(
                    f"QLabel {{ color: {_C.AMBER_150_C}; background: transparent;"
                    f" font-family: 'Courier New'; font-size: {13 * scale:.1f}pt;"
                    " font-weight: 700; }"
                )
                meta_label.setStyleSheet(
                    f"QLabel {{ color: {_C.BLUE_300}; background: transparent;"
                    f" font-family: 'Courier New'; font-size: {10 * scale:.1f}pt; }}"
                )
                zoom_label.setText(f"{round(scale * 100)}%")
                zoom_out_button.setEnabled(index > 0)
                zoom_in_button.setEnabled(index < len(self.SUMMARY_SCALES) - 1)

            def step_scale(delta):
                index = max(
                    0,
                    min(len(self.SUMMARY_SCALES) - 1,
                        getattr(self, '_summary_scale_index', 1) + delta)
                )
                apply_scale(index)

            zoom_out_button.clicked.connect(lambda: step_scale(-1))
            zoom_in_button.clicked.connect(lambda: step_scale(1))
            QShortcut(QKeySequence("Ctrl+="), dialog).activated.connect(lambda: step_scale(1))
            QShortcut(QKeySequence("Ctrl++"), dialog).activated.connect(lambda: step_scale(1))
            QShortcut(QKeySequence("Ctrl+-"), dialog).activated.connect(lambda: step_scale(-1))
            QShortcut(QKeySequence("Ctrl+0"), dialog).activated.connect(lambda: apply_scale(1))
            apply_scale(scale_index)

            # Remember the size the user left the window at.
            dialog.finished.connect(
                lambda _: setattr(self, '_summary_window_size', dialog.size())
            )

            dialog.setAttribute(Qt.WA_DeleteOnClose, True)
            dialog.destroyed.connect(
                lambda _=None, sid=session_id: self._summary_windows.pop(sid, None)
            )
            self._summary_windows[session_id] = dialog
            self._present_window(dialog)
            return True

        except Exception as e:
            logger.error(f"Failed to show summary: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            QMessageBox.critical(
                self,
                'Error',
                f"Failed to load summary: {str(e)}"
            )
            return False

    def _show_session_summary(self, row):
        """Show the summary for a session in a separate window."""
        session_id = self.sessions_list.item(row, 0).data(Qt.UserRole)
        session_name = self.sessions_list.item(row, 0).text()
        summary_status = self.sessions_list.item(row, 2).text()

        if session_id is None:
            return

        if summary_status != 'summarized':
            QMessageBox.information(
                self,
                'No Summary',
                f"Session '{session_name}' does not have a summary yet.\n\n"
                "Please transcribe and summarize the session first."
            )
            return

        self._open_summary_window(session_id, session_name)

    def _show_summary_by_session_id(self, session_id: int, session_name: str):
        """Show the summary for a session by session_id.

        Args:
            session_id: The session ID
            session_name: The session name
        """
        self._open_summary_window(session_id, session_name)

    def _on_auto_summary_toggled(self, checked):
        """Handle auto summary toggle from menu."""
        self.auto_summary_action.setChecked(checked)
        self._save_preferences()

    def _on_view_summary_icon_clicked(self):
        """Handle view summary icon button click - uses selected session."""
        try:
            session_id = None
            session_name = None
            
            # First check for selected session
            if self._selected_session_id:
                session_id = self._selected_session_id
                # Get session name from database
                sessions = self.session_manager.db.list_sessions()
                for s in sessions:
                    if s['id'] == session_id:
                        session_name = s['name']
                        break
                
                # Check summary status
                if session_id:
                    summaries = self.session_manager.db.get_summaries(session_id)
                    if not summaries:
                        QMessageBox.information(
                            self,
                            'No Summary',
                            f"Session '{session_name}' does not have a summary yet.\n\n"
                            "Please transcribe and summarize the session first."
                        )
                        return
            else:
                # Fall back to active session or most recent
                active_session = self.session_manager.get_active_session()
                if active_session:
                    session_id = active_session.id
                    session_name = active_session.name
                else:
                    sessions = self.session_manager.db.list_sessions()
                    if sessions:
                        session_id = sessions[0]['id']
                        session_name = sessions[0]['name']
            
            if not session_id:
                QMessageBox.information(
                    self,
                    'No Sessions',
                    'There are no sessions with summaries.'
                )
                return

            self._open_summary_window(session_id, session_name)

        except Exception as e:
            logger.error(f"Failed to view summary: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            QMessageBox.critical(self, 'Error', f'Failed to view summary: {str(e)}')

    def _update_summary_icon_state(self):
        """Update the summary icon button based on selected session."""
        if not hasattr(self, 'view_summary_icon_button'):
            return
        
        # Check if selected session has a summary
        if self._selected_session_id:
            try:
                summaries = self.session_manager.db.get_summaries(self._selected_session_id)
                self.view_summary_icon_button.setEnabled(len(summaries) > 0)
                self.view_summary_icon_button.setToolTip("View Summary" if summaries else "No summary available")
            except Exception:
                self.view_summary_icon_button.setEnabled(False)
        else:
            # Check active session
            active_session = self.session_manager.get_active_session() if self.session_manager else None
            if active_session:
                try:
                    summaries = self.session_manager.db.get_summaries(active_session.id)
                    self.view_summary_icon_button.setEnabled(len(summaries) > 0)
                    self.view_summary_icon_button.setToolTip("View Summary" if summaries else "No summary available")
                except Exception:
                    self.view_summary_icon_button.setEnabled(False)
            else:
                self.view_summary_icon_button.setEnabled(False)
                self.view_summary_icon_button.setToolTip("No session selected")
