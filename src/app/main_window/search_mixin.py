"""MainWindow search methods, moved verbatim from src/app/window.py (BU272)."""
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

from ..window import FindController, _MARKDOWN_MARKS  # defined in window.py before the mixins load

logger = logging.getLogger("src.app.window")

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QDialog = WindowName("QDialog")
choose_folders = WindowName("choose_folders")



class SearchMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _wire_find_bar(self):
        self._find_bar = PixelFindBar(self)
        self._find_bar.hide()
        self._find_bar_pane = None
        self._find_highlighted_row = None
        self._find = FindController(
            self._find_search_conversations,
            self._find_center_texts,
            self._find_right_texts,
        )
        self._find_bar.query_changed.connect(self._on_find_query_changed)
        self._find_bar.next_match.connect(lambda: self._find_step("next"))
        self._find_bar.prev_match.connect(lambda: self._find_step("prev"))
        self._find_bar.return_pressed.connect(self._on_find_return)
        self._find_bar.closed.connect(self._close_find_bar)

        self._find_shortcut = QShortcut(QKeySequence.Find, self)
        self._find_shortcut.activated.connect(self._open_find_bar)

    def _find_center_texts(self):
        return [
            r.property("message_text") or ""
            for r in self._layout_rows(self._answer_layout)
        ]

    def _find_right_texts(self):
        if getattr(self, '_saved_transcript_indices', None) is not None:
            return [self._transcript_records[i].display_text for i in self._saved_transcript_indices]
        texts = []
        for r in self._layout_rows(self._transcription_layout):
            t = r.property("find_text")
            if not t:
                bubble = bubble_of_row(r)
                t = bubble.label.text() if bubble is not None else ""
            texts.append(t or "")
        return texts

    def _find_search_conversations(self, terms):
        try:
            rows = self.session_manager.db.search_conversations(
                " ".join(terms), limit=200
            )
            return [r["id"] for r in rows]
        except Exception as e:  # noqa: BLE001
            logger.error(f"Find: conversation search failed: {e}")
            return []

    def _open_find_bar(self):
        pane = self._active_pane or "center"
        if self._find_bar.isVisible() and self._find_bar_pane == pane:
            self._find_bar.focus_field()
            return
        self._clear_find_highlight()
        self._find_bar_pane = pane
        self._find_bar.setParent(self._panes[pane])
        self._find.set_mode(pane)
        self._find_bar.show()
        self._find_bar.raise_()
        self._position_find_bar()
        self._find_bar.focus_field()
        self._on_find_query_changed(self._find_bar.query_text())

    def _position_find_bar(self):
        pane = self._find_bar_pane
        if not pane or not self._find_bar.isVisible():
            return
        host = self._panes[pane]
        margin = 10  # clears the panel's pixel-cut border + corner
        # Shrink to fit inside a narrow pane (sidebar / transcripts panel).
        avail = host.width() - 2 * margin
        width = max(150, min(self._find_bar.preferred_width, avail))
        self._find_bar.setFixedWidth(width)
        x = max(margin, host.width() - width - margin)
        self._find_bar.move(x, margin)

    def _close_find_bar(self):
        self._clear_find_highlight()
        if getattr(self, "_find_bar", None):
            self._find_bar.hide()
        pane = self._find_bar_pane
        self._find_bar_pane = None
        if pane and pane in self._panes:
            self._panes[pane].setFocus()

    def _clear_find_highlight(self):
        if getattr(self, '_find_bar_pane', None) == "right" and hasattr(self, '_saved_transcript'):
            self._saved_transcript.show_find(None)
        row = getattr(self, "_find_highlighted_row", None)
        if row is not None:
            bubble = bubble_of_row(row)
            if bubble is not None:
                bubble.set_highlighted(False)
                bubble.set_match_terms([])
            self._find_highlighted_row = None

    def _on_find_query_changed(self, query):
        self._clear_find_highlight()
        self._find.set_query(query)
        self._apply_find_current()
        self._find_bar.set_match_count(*self._find.match_label())

    def _find_step(self, direction):
        self._clear_find_highlight()
        (self._find.next if direction == "next" else self._find.prev)()
        self._apply_find_current()
        self._find_bar.set_match_count(*self._find.match_label())

    def _on_find_return(self):
        if self._find.mode == "left":
            conv_id = self._find.current()
            if conv_id is not None:
                self._load_conversation(conv_id)
            self._close_find_bar()
        else:
            self._find_step("next")

    def _apply_find_current(self):
        match = self._find.current()
        if match is None:
            return
        mode = self._find.mode
        if mode == "left":
            self._find_select_conversation(match)
            return
        if mode == "center":
            layout, scroll = self._answer_layout, self._answer_scroll_area
        else:
            layout, scroll = self._transcription_layout, self._transcription_scroll_area
            if getattr(self, '_saved_transcript_indices', None) is not None:
                self._saved_transcript.show_find(
                    match, FindController.parse_terms(self._find.query))
                return
        rows = self._layout_rows(layout)
        if not (0 <= match < len(rows)):
            return
        row = rows[match]
        bubble = bubble_of_row(row)
        if bubble is not None:
            bubble.set_highlighted(True)
            bubble.set_match_terms(FindController.parse_terms(self._find.query))
        self._find_highlighted_row = row
        scroll.ensureWidgetVisible(row, 0, 40)

    def _find_select_conversation(self, conv_id):
        lst = self.conversations_list
        for i in range(lst.count()):
            item = lst.item(i)
            if item.data(Qt.UserRole) == conv_id:
                lst.setCurrentItem(item)
                lst.scrollToItem(item)
                return

    def _recent_searches(self) -> list:
        stored = self._read_preferences().get('recent_searches')
        if not isinstance(stored, list):
            return []
        return [q for q in stored if isinstance(q, str) and q.strip()][:self._RECENT_SEARCHES_MAX]

    def _remember_search(self, query: str):
        query = " ".join((query or "").split())
        if not query:
            return
        recents = [q for q in self._recent_searches() if q.lower() != query.lower()]
        self._update_preferences({'recent_searches': [query, *recents][:self._RECENT_SEARCHES_MAX]})

    def _search_when(self, ts) -> str:
        """Short date for a search hit: "Today 14:32", "Sep 12 · 09:10"."""
        try:
            dt = datetime.fromtimestamp(ts) if ts else None
        except (ValueError, OSError, OverflowError, TypeError):
            dt = None
        if dt is None:
            return ""
        day = self._session_day_label(ts)
        if day in ("Today", "Yesterday"):
            return f"{day} {dt:%H:%M}"
        stamp = f"{dt:%b} {dt.day}" if dt.year == datetime.now().year else f"{dt:%b} {dt.day}, {dt.year}"
        return f"{stamp} · {dt:%H:%M}"

    def _search_hits(self, query: str, folder_ids=None) -> dict:
        """Run ``query`` against transcripts, summaries and chats.

        Returns ``{kind: [hit, ...]}`` where each hit is a display-ready dict
        (title / meta / snippet) plus what opening it needs.
        """
        db = self.session_manager.db
        terms = FindController.parse_terms(query)
        hits = {kind: [] for kind in self._SEARCH_LIMITS}

        transcripts, summaries, chats = keyword_rows(db, query, self._SEARCH_LIMITS, folder_ids)
        for r in transcripts:
            ts = r.get("timestamp") or 0
            source = {"mic": "Mic", "microphone": "Mic", "inserted": "Text"}.get(
                r.get("source"), "System")
            name = r.get("session_name") or f"Session {r.get('session_id')}"
            try:
                clock = datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else ""
            except (ValueError, OSError, OverflowError):
                clock = ""
            hits["transcript"].append({
                "kind": "transcript",
                "title": name,
                "meta": f"{source}  ·  {self._search_when(ts)}",
                "line_title": f"{clock}  ·  {source}" if clock else source,
                "group_label": f"{name}  ·  {self._session_day_label(ts)}",
                "snippet": search_snippet(r.get("text"), terms),
                "session_id": r.get("session_id"),
                "text": r.get("text") or "",
            })

        seen_sessions = set()
        for r in summaries:
            session_id = r.get("session_id")
            if session_id in seen_sessions:  # newest summary per session only
                continue
            seen_sessions.add(session_id)
            name = r.get("session_name") or f"Session {session_id}"
            content = _MARKDOWN_MARKS.sub("", r.get("content") or "")
            hits["summary"].append({
                "kind": "summary",
                "title": name,
                "meta": self._search_when(r.get("session_start_time") or r.get("created_at")),
                "snippet": search_snippet(content, terms, 200),
                "session_id": session_id,
                "session_name": name,
            })

        for r in chats:
            count = r.get("match_count") or 0
            meta = self._search_when(r.get("updated_at"))
            if count:
                meta = f"{count} message{'s' if count != 1 else ''}  ·  {meta}"
            hits["chat"].append({
                "kind": "chat",
                "title": r.get("title") or f"Conversation #{r.get('id')}",
                "meta": meta,
                "snippet": search_snippet(_MARKDOWN_MARKS.sub("", r.get("snippet") or ""), terms),
                "conv_id": r.get("id"),
            })
        return hits

    def _open_search_dialog(self):
        """Global keyword search over transcripts, summaries and chats.

        Opened from the sidebar "Search Chats" button. Results update as the
        user types (debounced, from ``_SEARCH_MIN_CHARS`` letters on); every
        whitespace-separated keyword must match
        (AND, case-insensitive). The kind chips filter the list - "All" shows
        a few hits of each kind with a "Show all" link. Opening a hit:

        - transcript: loads its session and lands the transcripts pane's find
          bar on that line, pre-filled so ▲/▼ walk the session's other hits;
        - summary: loads its session and opens the summary window;
        - chat: loads the conversation in the assistant panel.

        With no query the window lists recent searches (kept in preferences).
        """
        dialog = QDialog(self)
        dialog.setObjectName("SearchDialog")
        dialog.setWindowTitle("Search")
        from ..ui_kit import search_dialog_qss

        dialog.setStyleSheet(search_dialog_qss())
        dialog.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        dialog.setSizeGripEnabled(True)
        dialog.setMinimumSize(560, 420)
        dialog.resize(getattr(self, '_search_window_size', None) or QSize(780, 620))

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(theme.px('lg', 20), 16, theme.px('lg', 20), 16)
        layout.setSpacing(theme.px('md', 12))

        count_label = QLabel()
        count_label.setObjectName("SearchMuted")

        query_input = QLineEdit()
        query_input.setObjectName("SearchQuery")
        query_input.setAccessibleName("Search transcripts, summaries and chats")
        query_input.setPlaceholderText("Search transcripts, summaries and chats…")
        query_input.setClearButtonEnabled(True)
        layout.addWidget(query_input)

        folder_ids = self._active_folder_scope()
        filter_row = QHBoxLayout()
        folder_filter = QPushButton()
        folder_filter.setAccessibleName("Choose search folders")
        clear_folders = QPushButton("Clear folder filter")
        filter_row.addWidget(folder_filter)
        filter_row.addWidget(clear_folders)
        filter_row.addStretch()
        layout.addLayout(filter_row)

        def show_filter():
            label = self._folder_filter_text(folder_ids)
            folder_filter.setText(folder_filter.fontMetrics().elidedText(
                label, Qt.ElideRight, 360))
            folder_filter.setToolTip(label)
            clear_folders.setVisible(folder_ids is not None)

        def edit_filter():
            nonlocal folder_ids
            selected = choose_folders(dialog, self._list_folders(), folder_ids or ())
            if selected is not None:
                folder_ids = selected
                self._set_folder_scope(selected)
                show_filter()
                run_search()

        def clear_filter():
            nonlocal folder_ids
            folder_ids = None
            self._clear_scope()
            show_filter()
            run_search()

        folder_filter.clicked.connect(edit_filter)
        clear_folders.clicked.connect(clear_filter)
        show_filter()

        chip_row = QHBoxLayout()
        chip_row.setSpacing(8)
        kind_group = QButtonGroup(dialog)
        kind_group.setExclusive(True)
        chips = {}
        for key, label in self._SEARCH_KINDS:
            chip = QToolButton()
            chip.setObjectName("SearchKind")
            chip.setText(label)
            chip.setCheckable(True)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setProperty("kindKey", key)
            chip.setChecked(key == getattr(self, '_search_kind', 'all'))
            kind_group.addButton(chip)
            chip_row.addWidget(chip, 0)
            chips[key] = chip
        if kind_group.checkedButton() is None:
            chips["all"].setChecked(True)
        chip_row.addStretch(1)
        layout.addLayout(chip_row)

        scroll = QScrollArea()
        scroll.setObjectName("SearchScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        container = QWidget()
        container.setObjectName("SearchResults")
        list_layout = QVBoxLayout(container)
        list_layout.setContentsMargins(0, 0, 8, 4)
        list_layout.setSpacing(8)
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        hint = QLabel("↑ ↓ move  ·  Enter open  ·  Esc close")
        hint.setObjectName("SearchMuted")
        bottom_row.addWidget(hint, 1)
        bottom_row.addWidget(count_label)
        close_btn = QPushButton("Close")
        close_btn.setObjectName("SearchClose")
        close_btn.setCursor(Qt.PointingHandCursor)
        # Enter in the query field opens a hit; it must never "press" Close.
        close_btn.setAutoDefault(False)
        close_btn.setDefault(False)
        bottom_row.addWidget(close_btn, 0)
        layout.addLayout(bottom_row)

        state = {
            'query': '',
            'hits': {kind: [] for kind in self._SEARCH_LIMITS},
            'cards': [],     # [(card, hit)] in display order
            'selected': -1,
            'error': None,
            'short': False,  # something typed, but too little to search
        }
        debounce = QTimer(dialog)
        debounce.setSingleShot(True)
        debounce.setInterval(220)

        def current_kind():
            return kind_group.checkedButton().property("kindKey")

        def kind_count(kind):
            n = len(state['hits'][kind])
            return f"{n}+" if n >= self._SEARCH_LIMITS[kind] else str(n)

        def total_count():
            hits = state['hits']
            total = sum(len(v) for v in hits.values())
            capped = any(len(hits[k]) >= self._SEARCH_LIMITS[k] for k in hits)
            return total, f"{total}{'+' if capped else ''}"

        def refresh_chips():
            _total, total_text = total_count()
            for key, label in self._SEARCH_KINDS:
                if not state['query']:
                    chips[key].setText(label)
                elif key == "all":
                    chips[key].setText(f"{label}  {total_text}")
                else:
                    chips[key].setText(f"{label}  {kind_count(key)}")

        def clear_list():
            while list_layout.count():
                item = list_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
            state['cards'] = []
            state['selected'] = -1

        def select(index, reveal=True):
            cards = state['cards']
            if not cards:
                return
            index = max(0, min(index, len(cards) - 1))
            if 0 <= state['selected'] < len(cards):
                cards[state['selected']][0].set_selected(False)
            state['selected'] = index
            card = cards[index][0]
            card.set_selected(True)
            if reveal:
                scroll.ensureWidgetVisible(card, 0, 12)

        def add_card(hit, title=None, show_title=True, meta=None):
            card = PixelSearchResultCard(
                hit['kind'], title if title is not None else hit['title'],
                hit['meta'] if meta is None else meta,
                hit['snippet'], FindController.parse_terms(state['query']),
                show_title=show_title,
            )
            card.activated.connect(lambda h=hit: open_hit(h))
            list_layout.addWidget(card)
            state['cards'].append((card, hit))

        def add_message(text):
            label = QLabel(text)
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignCenter)
            label.setObjectName("SearchMuted")
            label.setStyleSheet("QLabel { padding: 40px 12px; font-size: 11pt; }")
            list_layout.addWidget(label)

        def forget_recents():
            self._update_preferences({'recent_searches': []})
            render()

        def render_start():
            recents = self._recent_searches()
            if recents:
                head = QHBoxLayout()
                head.setContentsMargins(0, 0, 0, 0)
                head_widget = QWidget()
                head_widget.setLayout(head)
                head.addWidget(pixel_group_header("Recent searches"), 1)
                forget = QToolButton()
                forget.setObjectName("SearchLink")
                forget.setText("Clear")
                forget.setCursor(Qt.PointingHandCursor)
                forget.setFocusPolicy(Qt.NoFocus)
                forget.clicked.connect(forget_recents)
                head.addWidget(forget, 0, Qt.AlignBottom)
                list_layout.addWidget(head_widget)
                for recent in recents:
                    btn = QPushButton()
                    btn.setObjectName("SearchRecent")
                    btn.setAutoDefault(False)
                    btn.setText(f"↺  {recent}")
                    btn.setCursor(Qt.PointingHandCursor)
                    btn.setFocusPolicy(Qt.NoFocus)
                    btn.clicked.connect(lambda _=False, q=recent: run_now(q))
                    list_layout.addWidget(btn)
                list_layout.addSpacing(8)
            tips = QLabel(
                "Search every transcript line, session summary and assistant chat at once.<br><br>"
                "&#8226;&nbsp;Several words: a result must contain <b>all</b> of them.<br>"
                "&#8226;&nbsp;Open a transcript hit to jump to that exact line in its session.<br>"
                "&#8226;&nbsp;Open a summary hit to read that session's summary.<br>"
                "&#8226;&nbsp;Ctrl+F searches inside the pane you're working in."
            )
            tips.setObjectName("SearchTips")
            tips.setTextFormat(Qt.RichText)
            tips.setWordWrap(True)
            list_layout.addWidget(tips)

        def render():
            clear_list()
            query = state['query']
            hits = state['hits']
            total, total_text = total_count()

            if not query:
                count_label.setText(
                    f"Type at least {self._SEARCH_MIN_CHARS} letters" if state['short'] else ""
                )
                render_start()
            elif state['loading']:
                count_label.setText("Searching…")
            elif state['error']:
                count_label.setText("")
                add_message(f"Search failed: {state['error']}")
            elif not total:
                count_label.setText("No matches")
                add_message(f"Nothing matches “{query}”.\n"
                            "Every word has to appear - try fewer or shorter keywords.")
            else:
                count_label.setText(f"{total_text} match{'es' if total != 1 else ''}")
                kind = current_kind()
                if kind == "all":
                    for key, label in self._SEARCH_KINDS[1:]:
                        kind_hits = hits[key]
                        if not kind_hits:
                            continue
                        list_layout.addWidget(pixel_group_header(label, len(kind_hits)))
                        for hit in kind_hits[:self._SEARCH_PREVIEW]:
                            add_card(hit)
                        if len(kind_hits) > self._SEARCH_PREVIEW:
                            more = QToolButton()
                            more.setObjectName("SearchLink")
                            more.setText(f"Show all {kind_count(key)} {label.lower()}  →")
                            more.setCursor(Qt.PointingHandCursor)
                            more.setFocusPolicy(Qt.NoFocus)
                            more.clicked.connect(lambda _=False, k=key: show_kind(k))
                            list_layout.addWidget(more, 0, Qt.AlignRight)
                elif not hits[kind]:
                    add_message(f"No {dict(self._SEARCH_KINDS)[kind].lower()} match “{query}”.")
                elif kind == "transcript":
                    # One header per session; the cards then only need the time.
                    groups = {}
                    for hit in hits["transcript"]:
                        groups.setdefault(hit['session_id'], []).append(hit)
                    for members in groups.values():
                        list_layout.addWidget(pixel_group_header(members[0]['group_label'], len(members)))
                        for hit in members:
                            add_card(hit, title=hit['line_title'], meta="")
                else:
                    for hit in hits[kind]:
                        add_card(hit)

            list_layout.addStretch(1)
            # Start at the top, so the first group header stays in view.
            scroll.verticalScrollBar().setValue(0)
            if state['cards']:
                select(0, reveal=False)

        search_request = 0

        def run_search():
            nonlocal search_request
            debounce.stop()
            search_request += 1
            request = search_request
            query = " ".join(query_input.text().split())
            state['short'] = 0 < len(query.replace(" ", "")) < self._SEARCH_MIN_CHARS
            if state['short']:
                query = ""
            state['query'] = query
            state['error'] = None
            state['hits'] = {kind: [] for kind in self._SEARCH_LIMITS}
            state['loading'] = bool(query)
            refresh_chips()
            render()
            if not query:
                return

            selected = folder_ids
            def complete(hits, error):
                if request != search_request:
                    return
                state['loading'] = False
                if error is None:
                    state['hits'] = hits
                else:
                    logger.error("Search dialog query failed: %s", error)
                    state['error'] = str(error)
                refresh_chips()
                render()
                if state.get('open_request') == request:
                    open_selected()

            def search():
                if request == search_request:
                    return (self._search_hits(query) if selected is None
                            else self._search_hits(query, selected))

            self.session_manager.submit_job(
                "search content", search,
                lambda hits, error: self._post_to_ui(lambda: complete(hits, error)))

        def run_now(query):
            query_input.blockSignals(True)
            query_input.setText(query)
            query_input.blockSignals(False)
            query_input.setFocus()
            run_search()

        def show_kind(kind):
            chips[kind].setChecked(True)
            on_kind_changed(chips[kind])

        def on_kind_changed(button):
            self._search_kind = button.property("kindKey")
            render()

        def open_hit(hit):
            self._remember_search(state['query'])
            dialog.accept()
            if hasattr(self, 'sessions_explorer') and self._workspace_name == 'sessions':
                self.sessions_explorer._opened_session = True
                self._show_workspace('chat')
            if hit['kind'] == "transcript":
                if hit['session_id'] is not None:
                    self._open_transcript_hit(hit['session_id'], hit['text'], state['query'])
            elif hit['kind'] == "summary":
                self._select_session_by_id(hit['session_id'])
                self._show_summary_by_session_id(hit['session_id'], hit['session_name'])
            else:
                self._load_conversation(hit['conv_id'])
                self._find_select_conversation(hit['conv_id'])

        def open_selected():
            if debounce.isActive():
                run_search()
            if state['loading']:
                state['open_request'] = search_request
                return
            if 0 <= state['selected'] < len(state['cards']):
                open_hit(state['cards'][state['selected']][1])

        class _QueryKeys(QObject):
            """Arrow keys move the selection; Enter opens it."""

            def eventFilter(self_, obj, event):
                if event.type() != QEvent.KeyPress:
                    return False
                key = event.key()
                if key == Qt.Key_Down:
                    select(state['selected'] + 1)
                    return True
                if key == Qt.Key_Up:
                    select(state['selected'] - 1)
                    return True
                if key == Qt.Key_PageDown:
                    select(state['selected'] + 5)
                    return True
                if key == Qt.Key_PageUp:
                    select(state['selected'] - 5)
                    return True
                if key in (Qt.Key_Return, Qt.Key_Enter):
                    open_selected()
                    return True
                return False

        query_keys = _QueryKeys(dialog)
        query_input.installEventFilter(query_keys)

        def on_text_changed(text):
            nonlocal search_request
            search_request += 1
            if len("".join(text.split())) >= self._SEARCH_MIN_CHARS:
                debounce.start()
            else:
                run_search()

        query_input.textChanged.connect(on_text_changed)
        debounce.timeout.connect(run_search)
        kind_group.buttonClicked.connect(on_kind_changed)
        close_btn.clicked.connect(dialog.reject)

        def on_finished(_result):
            nonlocal search_request
            search_request += 1
            debounce.stop()
            self._search_window_size = dialog.size()

        dialog.finished.connect(on_finished)

        run_search()
        query_input.setFocus()
        dialog.exec()
