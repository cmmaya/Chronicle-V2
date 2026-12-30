"""Moved verbatim from src/app/window.py (BU272)."""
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

logger = logging.getLogger("src.app.window")


SESSION_MIME = "application/x-chronicle-session-id"


FOLDER_ICONS = ("📁", "📚", "💼", "🎓", "🧪", "💡", "⭐", "🗂")


FOLDER_KINDS = (("Project", "project"), ("Course", "course"), ("Other", "other"))


FOLDER_DEFAULT_COLOR = _C.BLUE_500_A


def folder_label(folder: dict) -> str:
    """"📚 Calculus II": the folder's icon, then its name."""
    return f"{folder.get('icon') or FOLDER_ICONS[0]} {folder.get('name', '')}"


def folder_color_icon(color: Optional[str]) -> QIcon:
    pixmap = QPixmap(12, 12)
    pixmap.fill(QColor(color or FOLDER_DEFAULT_COLOR))
    return QIcon(pixmap)


def session_in_folder(session: dict, key) -> bool:
    """Folder sidebar filter: "all", "unfiled" or a folder id."""
    if key == "all":
        return True
    if key == "unfiled":
        return session.get("folder_id") is None
    return session.get("folder_id") == key


def parse_tag_names(text: str) -> list:
    """Comma-separated tag names, trimmed, without case-insensitive repeats."""
    names, seen = [], set()
    for part in (text or "").split(","):
        name = part.strip().lstrip("#").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


def scope_folder_id(scope_value) -> Optional[int]:
    """The folder id of a "folder:<id>" scope combo value, else None."""
    if isinstance(scope_value, str) and scope_value.startswith("folder:"):
        try:
            return int(scope_value.split(":", 1)[1])
        except ValueError:
            return None
    return None


def fill_folder_sidebar(sidebar, folders: list, sessions: list, selected, include_unfiled=True):
    """Rebuild the All / Unfiled / folder rows with counts; returns the
    selected key ("all" when the selected folder is gone)."""
    counts = {}
    for session in sessions:
        counts[session.get('folder_id')] = counts.get(session.get('folder_id'), 0) + 1
    rows = [("All sessions", "all", len(sessions), None)]
    if include_unfiled:
        rows.append(("Unfiled", "unfiled", counts.get(None, 0), None))
    rows += [(folder_label(f), f['id'], counts.get(f['id'], 0), f) for f in folders]
    if selected not in {key for _label, key, _count, _folder in rows}:
        selected = "all"
    kinds = {value: label for label, value in FOLDER_KINDS}
    sidebar.blockSignals(True)
    try:
        sidebar.clear()
        for label, key, count, folder in rows:
            item = QListWidgetItem(f"{label}  ({count})")
            item.setData(Qt.UserRole, key)
            if folder is not None:
                item.setIcon(folder_color_icon(folder.get('color')))
                kind = kinds.get(folder.get('kind'), "Other")
                item.setToolTip(f"{folder['name']} · {kind}\nRight-click to edit or delete")
            sidebar.addItem(item)
            if key == selected:
                sidebar.setCurrentItem(item)
    finally:
        sidebar.blockSignals(False)
    return selected


class SessionDragFilter(QObject):
    """Lets a session card be dragged onto a folder in the sidebar."""

    def __init__(self, card: QWidget, session_id: int):
        super().__init__(card)
        self._card = card
        self._session_id = session_id
        self._press = None

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press = event.position().toPoint()
        elif kind == QEvent.MouseButtonRelease:
            self._press = None
        elif (kind == QEvent.MouseMove and self._press is not None
              and event.buttons() & Qt.LeftButton
              and (event.position().toPoint() - self._press).manhattanLength()
              >= QApplication.startDragDistance()):
            self._press = None
            from PySide6.QtGui import QDrag
            mime = QMimeData()
            mime.setData(SESSION_MIME, str(self._session_id).encode())
            drag = QDrag(self._card)
            drag.setMimeData(mime)
            drag.setPixmap(self._card.grab().scaledToWidth(240, Qt.SmoothTransformation))
            drag.exec(Qt.MoveAction)
            return True
        return False


class FolderSidebar(QListWidget):
    """All / Unfiled / user folders; sessions dropped on a row move there."""

    session_dropped = Signal(int, object)  # session id, folder id (None = Unfiled)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AllSessionsFolders")
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setToolTip("Drag a session onto a folder to move it. Right-click a folder to edit it.")

    def _target(self, event):
        if not event.mimeData().hasFormat(SESSION_MIME):
            return None
        item = self.itemAt(event.position().toPoint())
        key = item.data(Qt.UserRole) if item is not None else None
        return None if key in (None, "all") else key

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(SESSION_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._target(event) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        key = self._target(event)
        if key is None:
            event.ignore()
            return
        try:
            session_id = int(bytes(event.mimeData().data(SESSION_MIME)).decode())
        except ValueError:
            event.ignore()
            return
        event.acceptProposedAction()
        self.session_dropped.emit(session_id, None if key == "unfiled" else key)


class SessionSuggestionDelegate(QStyledItemDelegate):
    """Lay out a session name and date using the header input typography."""

    def __init__(self, field, popup):
        super().__init__(popup)
        self._field = field
        self._popup = popup
        if theme.is_pixel():
            self._text, self._date = QColor(_C.AMBER_150_C), QColor(_C.BLUE_150)
            self._hover, self._selected = QColor(_C.BLUE_600_A), QColor(_C.SKY_550_B)
        else:
            self._text = QColor(theme.semantic("text"))
            self._date = QColor(theme.semantic("secondary"))
            self._hover = QColor(theme.semantic("hover"))
            self._selected = QColor(theme.semantic("pressed"))

    def _date_font(self):
        font = QFont(self._field.font())
        if font.pixelSize() > 0:
            font.setPixelSize(max(10, font.pixelSize() - 2))
        else:
            font.setPointSizeF(max(8, font.pointSizeF() - 1.5))
        return font

    def sizeHint(self, option, index):
        metrics = QFontMetrics(self._field.font())
        return QSize(0, max(38, metrics.height() + 16))

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect
        if index == self._popup.currentIndex():
            painter.fillRect(rect, self._selected)
        elif option.state & QStyle.State_MouseOver:
            painter.fillRect(rect, self._hover)

        content = rect.adjusted(12, 0, -12, 0)
        date = index.data(Qt.UserRole + 1)
        date_font = self._date_font()
        date_width = QFontMetrics(date_font).horizontalAdvance(date)
        if date and content.width() >= date_width + 90:
            painter.setFont(date_font)
            painter.setPen(self._date)
            painter.drawText(content, Qt.AlignRight | Qt.AlignVCenter, date)
            content.adjust(0, 0, -date_width - 16, 0)

        font = self._field.font()
        name = QFontMetrics(font).elidedText(index.data(Qt.DisplayRole), Qt.ElideRight, content.width())
        painter.setFont(font)
        painter.setPen(self._text)
        painter.drawText(content, Qt.AlignLeft | Qt.AlignVCenter, name)
        painter.restore()
