"""MainWindow folders methods, moved verbatim from src/app/window.py (BU272)."""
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

from .sidebar import FOLDER_DEFAULT_COLOR, FOLDER_ICONS, FOLDER_KINDS, folder_color_icon, folder_label, parse_tag_names

logger = logging.getLogger("src.app.window")

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QMenu = WindowName("QMenu")
QDialog = WindowName("QDialog")
choose_folders = WindowName("choose_folders")



class FoldersMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _open_log_folder(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.logs_dir())))

    def _list_folders(self) -> list:
        """The user's folders, or [] when they cannot be read."""
        try:
            return self.session_manager.db.list_folders()
        except Exception as e:
            logger.warning(f"Could not list folders: {e}")
            return []

    def _new_session_folder_id(self) -> Optional[int]:
        """Default folder for new sessions, if it still exists."""
        folder_id = self._get_preference("new_session_folder_id")
        if folder_id is None:
            return None
        return folder_id if any(f["id"] == folder_id for f in self._list_folders()) else None

    def _set_show_tags_on_cards(self, enabled: bool):
        self._set_preference("show_tags_on_cards", bool(enabled))
        if hasattr(self, 'sessions_explorer'):
            self.sessions_explorer.reload()
        if self._all_sessions_dialog is not None:
            self._refresh_all_sessions_window(self._all_sessions_dialog)

    def _active_folder_scope(self):
        if self.scope_combo.currentData() == 'folders':
            return getattr(self, '_folder_scope_ids', ())
        return None

    def _folder_filter_text(self, folder_ids):
        if folder_ids:
            return "Folders: " + ", ".join(folder_names(self._list_folders(), folder_ids))
        return "Choose folders…"

    def _activate_folder_scope(self, _index):
        folder_ids = self._active_folder_scope()
        if folder_ids is None:
            return
        selected = choose_folders(self, self._list_folders(), folder_ids)
        if selected is not None:
            self._set_folder_scope(selected)
        elif not folder_ids:
            previous = getattr(self, '_folder_scope_previous', 'any')
            self.scope_combo.setCurrentIndex(self.scope_combo.findData(previous))

    def _set_folder_scope(self, folder_ids):
        self._folder_scope_ids = folder_ids
        self.scope_combo.setCurrentIndex(self.scope_combo.findData('folders'))
        self._refresh_folder_scope_items()

    def _refresh_folder_scope_items(self):
        folder_ids = getattr(self, '_folder_scope_ids', ())
        label = self._folder_filter_text(folder_ids)
        for combo in (getattr(self, 'scope_combo', None),
                      getattr(self, '_detached_scope_combo', None)):
            if combo is None:
                continue
            index = combo.findData('folders')
            if index < 0:
                combo.addItem(label, 'folders')
                index = combo.findData('folders')
            combo.setItemText(index, label)
            combo.setItemData(index, label, Qt.ToolTipRole)
            combo.setToolTip(label if combo.currentData() == 'folders' else "")
        if folder_ids:
            self._update_scope_label()

    def _session_tag_map(self) -> dict:
        """{session id: [tag, ...]} for every tagged session, in one query."""
        tags = {}
        try:
            rows = self.session_manager.db.connection.execute('''
                SELECT st.session_id, t.id, t.name FROM session_tags st
                JOIN tags t ON t.id = st.tag_id ORDER BY t.name COLLATE NOCASE
            ''').fetchall()
        except Exception as e:
            logger.warning(f"Could not load session tags: {e}")
            return tags
        for session_id, tag_id, name in rows:
            tags.setdefault(session_id, []).append({'id': tag_id, 'name': name})
        return tags

    def _move_session_to_folder(self, session_id: int, folder_id: Optional[int], dialog=None):
        try:
            self.session_manager.db.set_session_folder(session_id, folder_id)
        except Exception as e:
            logger.error(f"Failed to move session {session_id}: {e}")
            QMessageBox.warning(dialog or self, "Move Session",
                                "Could not move the session. Try again.")
            return
        if dialog is not None:
            QTimer.singleShot(0, lambda: self._refresh_all_sessions_window(dialog))

    def _folder_editor(self, parent, folder: Optional[dict] = None) -> Optional[dict]:
        """Ask for a folder's name, kind, icon and colour; None on Cancel."""
        from PySide6.QtWidgets import QColorDialog, QDialogButtonBox, QFormLayout
        dialog = QDialog(parent)
        dialog.setWindowTitle("Edit Folder" if folder else "New Folder")
        form = QFormLayout(dialog)
        name = QLineEdit((folder or {}).get('name', ""))
        name.setPlaceholderText("e.g. Calculus II or Acme project")
        kind = QComboBox()
        for label, value in FOLDER_KINDS:
            kind.addItem(label, value)
        kind.setCurrentIndex(max(0, kind.findData((folder or {}).get('kind', 'other'))))
        icon = QComboBox()
        for glyph in FOLDER_ICONS:
            icon.addItem(glyph, glyph)
        icon.setCurrentIndex(max(0, icon.findData((folder or {}).get('icon'))))
        color = {'value': (folder or {}).get('color') or FOLDER_DEFAULT_COLOR}
        color_btn = QPushButton("Choose…")

        def show_color():
            color_btn.setIcon(folder_color_icon(color['value']))

        def pick_color():
            chosen = QColorDialog.getColor(QColor(color['value']), dialog, "Folder colour")
            if chosen.isValid():
                color['value'] = chosen.name()
                show_color()

        color_btn.clicked.connect(pick_color)
        show_color()
        error = QLabel()
        error.setStyleSheet(f"color: {_C.RED_300};")
        error.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)

        def accept():
            if not name.text().strip():
                error.setText("Give the folder a name.")
                error.show()
                return
            dialog.accept()

        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow("Name", name)
        form.addRow("Kind", kind)
        form.addRow("Icon", icon)
        form.addRow("Colour", color_btn)
        form.addRow(error)
        form.addRow(buttons)
        if dialog.exec() != QDialog.Accepted:
            return None
        return {'name': name.text().strip(), 'kind': kind.currentData(),
                'icon': icon.currentData(), 'color': color['value']}

    def _create_folder(self, parent) -> Optional[int]:
        values = self._folder_editor(parent)
        if values is None:
            return None
        try:
            folder_id = self.session_manager.db.create_folder(**values)
        except Exception as e:
            logger.error(f"Failed to create folder: {e}")
            QMessageBox.warning(parent, "New Folder", "Could not create the folder. Try again.")
            return None
        self._on_folders_changed()
        return folder_id

    def _edit_folder(self, parent, folder: dict) -> bool:
        values = self._folder_editor(parent, folder)
        if values is None:
            return False
        try:
            self.session_manager.db.update_folder(folder['id'], **values)
        except Exception as e:
            logger.error(f"Failed to update folder: {e}")
            QMessageBox.warning(parent, "Edit Folder", "Could not save the folder. Try again.")
            return False
        self._on_folders_changed()
        return True

    def _delete_folder(self, parent, folder: dict) -> bool:
        """Delete a folder after confirmation; its sessions become Unfiled."""
        try:
            count = len(self.session_manager.db.list_sessions(folder_id=folder['id']))
        except Exception:
            count = 0
        detail = (f"Its {count} session{'s' if count != 1 else ''} stay in Chronicle "
                  "and move to Unfiled." if count else "It has no sessions.")
        answer = QMessageBox.question(
            parent, "Delete Folder", f"Delete the folder “{folder['name']}”?\n\n{detail}",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            return False
        try:
            self.session_manager.db.delete_folder(folder['id'])
        except Exception as e:
            logger.error(f"Failed to delete folder: {e}")
            QMessageBox.warning(parent, "Delete Folder", "Could not delete the folder. Try again.")
            return False
        self._folder_scope_ids = tuple(
            None if folder_id == folder['id'] else folder_id
            for folder_id in getattr(self, '_folder_scope_ids', ())
        )
        self._on_folders_changed()
        return True

    def _folder_context_menu(self, sidebar, pos, parent):
        item = sidebar.itemAt(pos)
        key = item.data(Qt.UserRole) if item is not None else None
        menu = QMenu(sidebar)
        menu.addAction("New folder…", lambda: self._create_folder(parent))
        if isinstance(key, int):
            try:
                folder = self.session_manager.db.get_folder(key)
            except Exception:
                folder = None
            if folder is not None:
                menu.addAction("Edit folder…", lambda: self._edit_folder(parent, folder))
                menu.addAction("Study…", lambda: self._open_study(folder_id=folder["id"]))  # BU199
                menu.addSeparator()
                menu.addAction("Delete folder…", lambda: self._delete_folder(parent, folder))
        menu.exec(sidebar.viewport().mapToGlobal(pos))

    def _manage_folders_dialog(self, parent):
        """Settings → General → Folders: create, edit and delete folders."""
        dialog = QDialog(parent)
        dialog.setWindowTitle("Folders")
        dialog.resize(380, 320)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Folders group sessions by project, client or course."))
        folders = QListWidget()
        layout.addWidget(folders, 1)
        row = QHBoxLayout()
        buttons = {label: QPushButton(label) for label in ("New…", "Edit…", "Delete…", "Close")}
        for button in buttons.values():
            row.addWidget(button)
        layout.addLayout(row)

        def fill():
            folders.clear()
            for folder in self._list_folders():
                item = QListWidgetItem(folder_color_icon(folder.get('color')), folder_label(folder))
                item.setData(Qt.UserRole, folder)
                folders.addItem(item)
            has = folders.count() > 0
            if has:
                folders.setCurrentRow(0)
            buttons["Edit…"].setEnabled(has)
            buttons["Delete…"].setEnabled(has)

        def selected():
            item = folders.currentItem()
            return item.data(Qt.UserRole) if item is not None else None

        def run(action):
            folder = selected()
            if folder is not None and action(dialog, folder):
                fill()

        def create():
            if self._create_folder(dialog) is not None:
                fill()

        buttons["New…"].clicked.connect(create)
        buttons["Edit…"].clicked.connect(lambda: run(self._edit_folder))
        buttons["Delete…"].clicked.connect(lambda: run(self._delete_folder))
        buttons["Close"].clicked.connect(dialog.accept)
        folders.itemDoubleClicked.connect(lambda _item: run(self._edit_folder))
        fill()
        dialog.exec()

    def _on_folders_changed(self):
        """Folders were created, edited or deleted: refresh what lists them."""
        self._refresh_folder_scope_items()
        if hasattr(self, 'sessions_explorer'):
            self.sessions_explorer.reload()
        if self._all_sessions_dialog is not None:
            self._refresh_all_sessions_window(self._all_sessions_dialog)

    def _add_folder_actions(self, menu: QMenu, session: dict, dialog):
        """"Move to folder" and "Tags…" in a session card's actions menu."""
        move = menu.addMenu("Move to folder")
        current = session.get('folder_id')
        targets = [("Unfiled", None)] + [(folder_label(f), f['id']) for f in self._list_folders()]
        for label, folder_id in targets:
            action = move.addAction(label, lambda fid=folder_id: self._move_session_to_folder(
                session['id'], fid, dialog))
            action.setCheckable(True)
            action.setChecked(folder_id == current)
        move.addSeparator()
        move.addAction("New folder…", lambda: self._create_and_move(session['id'], dialog))
        menu.addAction("Tags…", lambda: self._edit_session_tags(session['id'], dialog))

    def _edit_session_tags(self, session_id: int, dialog) -> bool:
        db = self.session_manager.db
        try:
            current = [t['name'] for t in db.list_tags(session_id)]
        except Exception:
            current = []
        text, ok = QInputDialog.getText(
            dialog, "Session Tags", "Tags, separated by commas (e.g. exam, integrals):",
            text=", ".join(current))
        if not ok:
            return False
        try:
            self._apply_session_tags(session_id, parse_tag_names(text))
        except Exception as e:
            logger.error(f"Failed to save tags for session {session_id}: {e}")
            QMessageBox.warning(dialog, "Session Tags", "Could not save the tags. Try again.")
            return False
        self._refresh_all_sessions_window(dialog)
        return True

    def _apply_session_tags(self, session_id: int, names: list):
        """Make the session's tags exactly ``names``, creating new tags."""
        db = self.session_manager.db
        existing = {t['name'].lower(): t['id'] for t in db.list_tags()}
        wanted = set()
        for name in names:
            tag_id = existing.get(name.lower())
            if tag_id is None:
                tag_id = db.create_tag(name)
            wanted.add(tag_id)
            db.add_session_tag(session_id, tag_id)
        for tag in db.list_tags(session_id):
            if tag['id'] not in wanted:
                db.remove_session_tag(session_id, tag['id'])

    def _add_tag_chips(self, card, tags: list, on_click):
        """A row of "#tag" chips under the card's name; a click filters."""
        if not tags:
            return
        row = QHBoxLayout()
        row.setSpacing(4)
        row.setContentsMargins(0, 0, 0, 0)
        for tag in tags[:6]:
            chip = QToolButton()
            chip.setText(f"#{tag['name']}")
            chip.setToolTip(f"Show only sessions tagged {tag['name']}")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setFocusPolicy(Qt.NoFocus)
            chip.setStyleSheet(
                f"QToolButton {{ color: {_C.AMBER_150_B}; background: transparent; border: 1px solid {_C.BLUE_500_A};"
                " border-radius: 4px; padding: 0px 5px; font-size: 8pt; }"
                f"QToolButton:hover {{ background: {_C.BLUE_600_A}; }}")
            chip.clicked.connect(lambda _checked=False, t=tag: on_click(t))
            row.addWidget(chip)
        row.addStretch(1)
        text_col = card.layout().itemAt(0).layout()
        text_col.addLayout(row)
        card.tag_chips = row

    def _export_folder(self, parent):
        try:
            folders = exporter.list_export_folders(self.session_manager.db)
        except Exception:
            logger.exception("Could not list folders for export")
            QMessageBox.warning(parent, "Export Folder", "Could not load folders. Try again.")
            return
        if not folders:
            QMessageBox.information(parent, "Export Folder",
                                    "No session folders are available to export.")
            return
        labels = [f"{name} (#{folder_id})" for folder_id, name in folders]
        label, accepted = QInputDialog.getItem(parent, "Export Folder", "Folder", labels, 0, False)
        if not accepted:
            return
        folder_id, name = folders[labels.index(label)]
        options = self._choose_export_options(parent, folder=True)
        if options is None:
            return
        _, selected = options
        stem = exporter.filename_stem("{title}", name, "", folder_id)
        target = self._choose_export_file(parent, stem, "zip")
        if target:
            pattern = self._export_pattern()
            self._submit_export(
                lambda: exporter.write_folder(self.session_manager.db, folder_id,
                                              selected, pattern, target),
                target,
            )
