"""MainWindow All Sessions browser methods, moved verbatim from src/app/window.py (BU273)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QApplication, QScrollArea, QLineEdit, QInputDialog, QButtonGroup, QProgressBar,
)
from PySide6.QtCore import Qt, QTimer, QSize
from typing import Optional
from datetime import datetime, timedelta
from .. import theme
from ..pixel_widgets import (
    PixelPanel, PixelSectionTitle, PixelSessionCard, pixel_filter_chip, pixel_group_header, corporate_button_qss,
)
from ...audio.session_audio import AUDIO_REMOVED
from ..settings_dialog import interface_text
from ..session import Session
from ..main_window.sidebar import (
    session_in_folder, fill_folder_sidebar, SessionDragFilter, FolderSidebar,
)
from ..window import logger

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMenu = WindowName("QMenu")
QDialog = WindowName("QDialog")


class AllSessionsMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    # ------------------------------------------------------------------
    # "All Sessions" browser window
    # ------------------------------------------------------------------
    _ALL_SESSIONS_MENU_QSS = f"""
        QMenu {{
            background-color: {_C.BLUE_850_C};
            border: 2px solid {_C.BLUE_500_A};
            color: {_C.AMBER_150_C};
            padding: 5px;
            font-family: "Courier New";
            font-size: 13px;
        }}
        QMenu::item {{ padding: 6px 24px 6px 14px; border-radius: 4px; }}
        QMenu::item:selected {{ background-color: {_C.BLUE_550}; }}
        QMenu::item:disabled {{ color: {_C.BLUE_500_C}; }}
        QMenu::separator {{ height: 1px; background: {_C.BLUE_600}; margin: 5px 6px; }}
    """

    _ALL_SESSIONS_DIALOG_QSS = f"""
        QDialog#AllSessionsDialog {{ background: {_C.BLUE_850}; }}
        QLabel#AllSessionsMuted {{
            color: {_C.BLUE_300}; font-family: "Courier New"; font-size: 9pt;
        }}
        QProgressBar#AllSessionsProgress {{
            background: {_C.BLUE_850_C}; border: 2px solid {_C.BLUE_600}; border-radius: 5px;
        }}
        QProgressBar#AllSessionsProgress::chunk {{ background: {_C.ORANGE_500}; border-radius: 2px; }}
        QLineEdit#AllSessionsFilter {{
            border-radius: 6px;
            padding: 5px 10px;
            min-height: 22px;
            font-family: "Courier New";
            font-size: 10pt;
            font-weight: 700;
        }}
        QLineEdit#AllSessionsFilter:focus {{ border: 2px solid {_C.AMBER_100}; }}
        QPushButton#AllSessionsUpload, QPushButton#AllSessionsUploadTranscript,
        QPushButton#AllSessionsClose {{
            border-radius: 5px;
            padding: 0px 16px;
            font-family: "Courier New";
            font-size: 9.5pt;
            font-weight: 700;
        }}
        QPushButton#AllSessionsUpload, QPushButton#AllSessionsUploadTranscript {{
            color: {_C.BLUE_850_A};
            background: {_C.ORANGE_500};
            border: 2px solid {_C.ORANGE_350};
        }}
        QPushButton#AllSessionsUpload:hover,
        QPushButton#AllSessionsUploadTranscript:hover {{ background: {_C.ORANGE_400}; }}
        QPushButton#AllSessionsUpload:pressed,
        QPushButton#AllSessionsUploadTranscript:pressed {{ background: {_C.ORANGE_550}; border-color: {_C.ORANGE_500}; }}
        QPushButton#AllSessionsClose {{
            color: {_C.AMBER_150_C};
            background: transparent;
            border: 2px solid {_C.BLUE_500_A};
        }}
        QPushButton#AllSessionsClose:hover {{ background: {_C.BLUE_600_A}; }}
        QPushButton#AllSessionsClose:pressed {{ background: {_C.BLUE_700_B}; }}
    """

    # (key, label) for the segmented filter above the card list.
    _ALL_SESSIONS_FILTERS = (
        ("all", "All"),
        ("needs_transcript", "Needs transcript"),
        ("needs_summary", "Needs summary"),
    )

    def _apply_light_card_state(self, card, session_id, waiting=None):
        """A Light session's Transcript chip: waiting, or progress (BU180)."""
        manager = self.session_manager
        percent = manager.processing_progress(session_id)
        if waiting is None:
            waiting = manager.light_waiting_ids()
        if percent is not None:
            card.transcript_chip.set_state('busy', f'Transcribing… {percent}%')
        elif session_id in waiting:
            card.transcript_chip.set_state('busy', 'Transcribe later')
            card.transcript_chip.setToolTip(
                'Light mode: transcribed automatically when the condition in '
                'Settings > Storage & Performance > Processing mode is met.')

    def _live_session_state(self):
        """``(session_id, "recording" | "paused")`` for the session being
        captured right now, or None. Read from the in-memory session manager,
        not the DB ``status`` column, which can be left "active" by a crash."""
        current = getattr(self.session_manager, 'current_session', None)
        if current is None:
            return None
        if current.status == Session.STATUS_ACTIVE:
            return (current.id, 'recording')
        if current.status == Session.STATUS_PAUSED:
            return (current.id, 'paused')
        return None

    def _load_sessions_for_browser(self) -> list:
        """All sessions, newest first, with the stored status flags reconciled
        against the transcripts / summaries that actually exist.

        One EXISTS-based query for the whole list (list_sessions_with_flags)
        instead of a get_transcripts()/get_summaries() round trip per
        session - the previous version fetched every transcript row of every
        session just to check whether the list was non-empty.
        """
        sessions = self.session_manager.db.list_sessions_with_flags()
        for session in sessions:
            if session.get('transcription_status', 'none') == 'none' and session['has_transcripts']:
                session['transcription_status'] = 'transcribed'
            if session.get('summary_status', 'none') == 'none' and session['has_summary']:
                session['summary_status'] = 'summarized'
        return sessions

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        seconds = max(0, int(seconds))
        hours, rest = divmod(seconds, 3600)
        minutes, secs = divmod(rest, 60)
        return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"

    def _session_card_meta(self, session: dict, live_state) -> str:
        """Second line of a session card: time span / duration, or live timer."""
        from datetime import datetime

        start = session.get('start_time') or 0
        end = session.get('end_time') or 0
        try:
            start_dt = datetime.fromtimestamp(start) if start else None
        except (ValueError, OSError, OverflowError):
            start_dt = None
        start_str = start_dt.strftime('%H:%M') if start_dt else 'Unknown time'

        if live_state == 'recording':
            current = self.session_manager.current_session
            began = getattr(current, 'start_time', None) or start_dt
            elapsed = (datetime.now() - began).total_seconds() if began else 0
            return f"Started {start_str}  ·  recording {self._format_elapsed(elapsed)}"
        if live_state == 'paused':
            return f"Started {start_str}  ·  paused"

        if session.get('origin') == 'text':
            day = start_dt.strftime('%d %b %Y') if start_dt else 'Unknown date'
            return f"{day}  ·  Inserted transcript"

        if start and end and end > start:
            try:
                end_str = datetime.fromtimestamp(end).strftime('%H:%M')
            except (ValueError, OSError, OverflowError):
                end_str = ''
            minutes = max(1, round((end - start) / 60))
            duration = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"
            return f"{start_str} – {end_str}  ·  {duration}" if end_str else f"{start_str}  ·  {duration}"
        return start_str

    @staticmethod
    def _session_day_label(start_time) -> str:
        """Group title for a session's day: Today / Yesterday / weekday + date."""
        from datetime import datetime, date, timedelta

        if not start_time:
            return "Undated"
        try:
            day = datetime.fromtimestamp(start_time).date()
        except (ValueError, OSError, OverflowError):
            return "Undated"
        today = date.today()
        if day == today:
            return "Today"
        if day == today - timedelta(days=1):
            return "Yesterday"
        return f"{day:%a} · {day:%b} {day.day}, {day.year}"

    def _show_all_sessions_window(self):
        """Browse every session as cards grouped by day (BU102).

        Each card shows the session's processing state, an Open button and a
        "•••" actions menu; the session being recorded right now is marked
        with a pulsing LIVE (or PAUSED) badge and a running timer.
        """
        if isinstance(getattr(self, 'sessions_explorer', None), QWidget):
            if self._workspace_name == 'sessions':
                self._refresh_workspace_sessions()
            else:
                self._show_workspace('sessions')
            return
        from datetime import datetime

        dialog = QDialog(self)
        dialog.setObjectName("AllSessionsDialog")
        dialog.setWindowTitle(interface_text("All Sessions"))
        dialog.setStyleSheet(self._ALL_SESSIONS_DIALOG_QSS)
        if not theme.is_pixel():
            # BU158: uploads are the white primary pills, Close a dark one.
            dialog.setStyleSheet(
                self._ALL_SESSIONS_DIALOG_QSS
                + corporate_button_qss("primary", "QPushButton#AllSessionsUpload", 32)
                + corporate_button_qss("primary", "QPushButton#AllSessionsUploadTranscript", 32)
                + corporate_button_qss("secondary", "QPushButton#AllSessionsClose", 32))
        dialog.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        dialog.setSizeGripEnabled(True)
        dialog.setMinimumSize(700, 460)
        dialog.resize(getattr(self, '_all_sessions_window_size', None) or QSize(920, 640))
        self._all_sessions_dialog = dialog

        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = PixelPanel()
        outer.addWidget(panel)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(theme.px('md', 18), 16, theme.px('md', 18), theme.px('md', 14))
        layout.setSpacing(theme.px('sm', 10))

        # Title row: heading on the left, counts on the right.
        title_row = QHBoxLayout()
        title_row.addWidget(PixelSectionTitle("ALL SESSIONS"), 1)
        count_label = QLabel()
        count_label.setObjectName("AllSessionsMuted")
        count_label.setTextFormat(Qt.RichText)
        title_row.addWidget(count_label, 0)
        export_folder_btn = QPushButton("Export Folder…")
        export_folder_btn.setToolTip("Save a folder’s sessions as a ZIP of Markdown files")
        export_folder_btn.clicked.connect(lambda: self._export_folder(dialog))
        title_row.addWidget(export_folder_btn, 0)
        open_items_btn = QPushButton("Open action items")
        open_items_btn.setToolTip("Everything still to do across your sessions")
        open_items_btn.clicked.connect(lambda: self._open_action_items(None, "", dialog))
        title_row.addWidget(open_items_btn, 0)
        study_folder_btn = QPushButton("Study Folder…")  # BU199
        study_folder_btn.setToolTip("Make a study guide, flashcards and practice questions from a course folder")
        study_folder_btn.clicked.connect(lambda: self._study_folder(dialog))
        title_row.addWidget(study_folder_btn, 0)
        layout.addLayout(title_row)

        # Filter row: free-text search plus the segmented status filter.
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        search = QLineEdit()
        search.setObjectName("AllSessionsFilter")
        search.setPlaceholderText("Search by name or date…")
        search.setClearButtonEnabled(True)
        filter_row.addWidget(search, 1)
        filter_group = QButtonGroup(dialog)
        filter_group.setExclusive(True)
        for key, label in self._ALL_SESSIONS_FILTERS:
            chip = pixel_filter_chip(label)
            chip.setProperty("filterKey", key)
            chip.setChecked(key == getattr(self, '_all_sessions_filter', 'all'))
            filter_group.addButton(chip)
            filter_row.addWidget(chip, 0)
        if filter_group.checkedButton() is None:
            filter_group.buttons()[0].setChecked(True)
        # BU190: the tag being filtered on; click its ✕ to clear it.
        tag_filter_btn = QPushButton()
        tag_filter_btn.setToolTip("Show sessions with any tag again")
        tag_filter_btn.hide()
        filter_row.addWidget(tag_filter_btn, 0)
        layout.addLayout(filter_row)

        # Scrolling column of session cards.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        list_layout = QVBoxLayout(container)
        list_layout.setContentsMargins(0, 0, 8, 4)
        list_layout.setSpacing(8)
        scroll.setWidget(container)
        # BU190: folder sidebar to the left of the cards.
        body_row = QHBoxLayout()
        body_row.setSpacing(theme.px('sm', 10))
        folder_column = QVBoxLayout()
        folder_column.setSpacing(theme.px('sm', 6))
        folder_sidebar = FolderSidebar()
        folder_sidebar.setFixedWidth(190)
        folder_column.addWidget(folder_sidebar, 1)
        new_folder_btn = QPushButton("+ New folder")
        new_folder_btn.setToolTip("Create a folder for a project, client or course")
        folder_column.addWidget(new_folder_btn, 0)
        body_row.addLayout(folder_column, 0)
        body_row.addWidget(scroll, 1)
        layout.addLayout(body_row, 1)

        # Bottom bar: usage hint, then upload / close. No Refresh: the list
        # already reloads after every action and whenever recording changes.
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        hint = QLabel("Double-click a card or press Open to load a session")
        hint.setObjectName("AllSessionsMuted")
        bottom_row.addWidget(hint, 1)
        # Upload progress: hidden until an upload is running.
        progress = QProgressBar()
        progress.setObjectName("AllSessionsProgress")
        progress.setRange(0, 100)
        progress.setTextVisible(False)
        progress.setFixedSize(180, 12)
        progress.hide()
        bottom_row.addWidget(progress, 0, Qt.AlignVCenter)
        upload_btn = QPushButton("Upload Audio")
        upload_btn.setObjectName("AllSessionsUpload")
        upload_btn.setToolTip("Add a WAV, iPhone (.m4a) or WhatsApp (.opus) recording as a new session and transcribe it")
        upload_transcript_btn = QPushButton("Upload Transcript")
        upload_transcript_btn.setObjectName("AllSessionsUploadTranscript")
        upload_transcript_btn.setToolTip("Add a .txt transcript as a new session and summarize it")
        close_btn = QPushButton("Close")
        close_btn.setObjectName("AllSessionsClose")
        for btn in (upload_btn, upload_transcript_btn, close_btn):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
        bottom_row.addWidget(upload_btn, 0)
        bottom_row.addWidget(upload_transcript_btn, 0)
        bottom_row.addWidget(close_btn, 0)
        layout.addLayout(bottom_row)

        state = {
            'sessions': [],
            'cards': {},       # session_id -> PixelSessionCard (visible ones)
            'order': [],       # visible session ids, top to bottom
            'selected': None,
            'live': None,      # last seen _live_session_state()
            'busy': {},        # session_id -> (chip attribute, text) while a job runs
            'folder': getattr(self, '_all_sessions_folder', 'all'),  # BU190
            'tag': None,       # (tag id, name) filter, BU190
            'tags': {},        # session_id -> [tag dict], BU190
        }

        def open_session(session_id):
            self._select_session_by_id(session_id)
            QApplication.processEvents()
            logger.info(f"Selected session from All Sessions window: {session_id}")
            dialog.close()

        def select(session_id):
            previous = state['cards'].get(state['selected'])
            if previous is not None:
                previous.set_selected(False)
            state['selected'] = session_id
            card = state['cards'].get(session_id)
            if card is not None:
                card.set_selected(True)

        def matches(session) -> bool:
            if not session_in_folder(session, state['folder']):
                return False
            if state['tag'] is not None and state['tag'][0] not in {
                    t['id'] for t in state['tags'].get(session['id'], [])}:
                return False
            key = filter_group.checkedButton().property("filterKey")
            trans_ready = session['transcription_status'] == 'transcribed'
            sum_ready = session['summary_status'] == 'summarized'
            if key == 'needs_transcript' and trans_ready:
                return False
            if key == 'needs_summary' and (sum_ready or not trans_ready):
                return False
            needle = search.text().strip().lower()
            if not needle:
                return True
            start = session.get('start_time') or 0
            try:
                stamp = datetime.fromtimestamp(start).strftime('%Y-%m-%d %H:%M') if start else ''
            except (ValueError, OSError, OverflowError):
                stamp = ''
            return needle in session['name'].lower() or needle in stamp

        def clear_list():
            while list_layout.count():
                item = list_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
            state['cards'] = {}
            state['order'] = []

        def set_tag(tag):
            state['tag'] = (tag['id'], tag['name']) if tag else None
            tag_filter_btn.setText(f"#{tag['name']}  ✕" if tag else "")
            tag_filter_btn.setVisible(tag is not None)
            render()

        def render():
            clear_list()
            show_tags = bool(self._get_preference("show_tags_on_cards", True))
            live = state['live']
            live_id = live[0] if live else None
            sessions = state['sessions']
            visible = [s for s in sessions if matches(s)]

            total = len(sessions)
            counts = f"{total} session{'s' if total != 1 else ''}"
            if len(visible) != total:
                counts = f"{len(visible)} of {counts}"
            if live:
                dot = _C.RED_300 if live[1] == 'recording' else _C.ORANGE_400_A
                word = "recording" if live[1] == 'recording' else "paused"
                counts += f'  ·  <span style="color:{dot};">●</span> 1 {word}'
            count_label.setText(counts)

            if not visible:
                if total and state['folder'] != 'all' and not any(
                        session_in_folder(s, state['folder']) for s in sessions):
                    message = ("No sessions in this folder yet.\n"
                               "Drag a session here, or pick this folder when you start one.")
                elif total:
                    message = "No sessions match this search or filter."
                else:
                    message = "No sessions yet.\nStart a recording and it will show up here."
                empty = QLabel(message)
                empty.setAlignment(Qt.AlignCenter)
                empty.setObjectName("AllSessionsMuted")
                empty.setStyleSheet("QLabel { padding: 40px 0; font-size: 11pt; }")
                list_layout.addWidget(empty)
                list_layout.addStretch(1)
                return

            groups = []  # [(label, [session, ...])], preserving newest-first order
            for session in visible:
                label = self._session_day_label(session.get('start_time'))
                if not groups or groups[-1][0] != label:
                    groups.append((label, []))
                groups[-1][1].append(session)

            light_waiting = self.session_manager.light_waiting_ids()  # BU180
            for label, members in groups:
                list_layout.addWidget(pixel_group_header(label, len(members)))
                for session in members:
                    session_id = session['id']
                    live_state = live[1] if session_id == live_id else None
                    card = PixelSessionCard(
                        session['name'],
                        self._session_card_meta(session, live_state),
                        session['transcription_status'] == 'transcribed',
                        session['summary_status'] == 'summarized',
                        live_state=live_state,
                        shot_count=session.get('screenshot_count', 0),
                        doc_count=session.get('document_count', 0),
                    )
                    if session.get("audio_removed_at") and not live_state:
                        card.transcript_chip.set_state("ready", "text only")
                        card.transcript_chip.setToolTip(AUDIO_REMOVED)
                    card.screenshots_requested.connect(
                        lambda sid=session_id, name=session['name']:
                        self._show_screenshots_by_session_id(sid, name))
                    card.documents_requested.connect(
                        lambda sid=session_id, name=session['name']:
                        self._open_session_documents(sid, name, dialog))
                    card.actions_button.setMenu(
                        self._build_session_actions_menu(session, card, dialog, live_state)
                    )
                    busy = state['busy'].get(session_id)
                    if busy is not None:
                        getattr(card, busy[0]).set_state('busy', busy[1])
                    self._apply_light_card_state(card, session_id, light_waiting)
                    self._apply_diarization_card_state(card, session)
                    card.progress.done.connect(
                        lambda sid=session_id: self._on_diarization_strip_done(sid))
                    card.clicked.connect(lambda sid=session_id: select(sid))
                    card.open_requested.connect(lambda sid=session_id: open_session(sid))
                    card.installEventFilter(SessionDragFilter(card, session_id))  # BU190
                    if show_tags:
                        self._add_tag_chips(card, state['tags'].get(session_id, []), set_tag)
                    list_layout.addWidget(card)
                    state['cards'][session_id] = card
                    state['order'].append(session_id)

            list_layout.addStretch(1)
            if state['selected'] in state['cards']:
                state['cards'][state['selected']].set_selected(True)

        def reload():
            state['live'] = self._live_session_state()
            try:
                state['sessions'] = self._load_sessions_for_browser()
            except Exception as e:
                logger.error(f"Failed to list sessions: {e}")
                state['sessions'] = []
            state['tags'] = self._session_tag_map()
            state['folder'] = fill_folder_sidebar(
                folder_sidebar, list(self._list_folders()), state['sessions'], state['folder'])
            render()

        def on_folder_selected(item):
            if item is None:
                return
            state['folder'] = item.data(Qt.UserRole)
            self._all_sessions_folder = state['folder']
            render()

        def on_session_dropped(session_id, folder_id):
            self._move_session_to_folder(session_id, folder_id, dialog)

        def new_folder():
            folder_id = self._create_folder(dialog)
            if folder_id is not None:
                state['folder'] = folder_id
                self._all_sessions_folder = folder_id
                reload()

        folder_sidebar.currentItemChanged.connect(lambda item, _prev: on_folder_selected(item))
        folder_sidebar.session_dropped.connect(on_session_dropped)
        folder_sidebar.customContextMenuRequested.connect(
            lambda pos: self._folder_context_menu(folder_sidebar, pos, dialog))
        new_folder_btn.clicked.connect(new_folder)
        tag_filter_btn.clicked.connect(lambda: set_tag(None))

        def on_filter_changed(button):
            self._all_sessions_filter = button.property("filterKey")
            render()

        def open_selected():
            session_id = state['selected'] if state['selected'] in state['cards'] else None
            if session_id is None and state['order']:
                session_id = state['order'][0]
            if session_id is not None:
                open_session(session_id)

        def focus_session(session_id):
            # Clear search / filter so the card is listed, then select it and
            # scroll it into view. New cards are shown and laid out over the
            # next few event-loop passes, so the scroll waits for them.
            search.clear()
            for chip in filter_group.buttons():
                chip.setChecked(chip.property("filterKey") == "all")
            self._all_sessions_filter = "all"
            reload()
            select(session_id)
            card = state['cards'].get(session_id)
            if card is not None:
                QTimer.singleShot(30, lambda: scroll.ensureWidgetVisible(card))
            return card

        # Live indicator: blink the badge, advance the timer, and rebuild the
        # list if recording starts, stops, pauses or resumes meanwhile.
        def tick():
            live = self._live_session_state()
            if live != state['live']:
                reload()
                return
            waiting = self.session_manager.light_waiting_ids()
            for sid in waiting | self.session_manager.sessions_in_progress():
                if sid in state['cards']:
                    self._apply_light_card_state(state['cards'][sid], sid, waiting)
            if not live:
                return
            card = state['cards'].get(live[0])
            if card is None:
                return
            card.live_badge.pulse()
            session = next((s for s in state['sessions'] if s['id'] == live[0]), None)
            if session is not None:
                card.set_meta(self._session_card_meta(session, live[1]))

        live_timer = QTimer(dialog)
        live_timer.setInterval(600)
        live_timer.timeout.connect(tick)

        search.textChanged.connect(lambda _text: render())
        search.returnPressed.connect(open_selected)
        filter_group.buttonClicked.connect(on_filter_changed)
        upload_btn.clicked.connect(lambda: self._upload_audio_from_all_sessions(dialog))
        upload_transcript_btn.clicked.connect(lambda: self._upload_transcript_from_all_sessions(dialog))
        close_btn.clicked.connect(dialog.close)

        # Upload progress. The bar is determinate but the work is not: it
        # creeps toward the current stage's ceiling and jumps to full when the
        # last job ends, so it reads as "working" without promising a time.
        hint_text = hint.text()
        busy_state = {'jobs': 0, 'value': 0.0, 'ceiling': 0, 'generation': 0}
        progress_timer = QTimer(dialog)
        progress_timer.setInterval(100)

        def advance_progress():
            busy_state['value'] += (busy_state['ceiling'] - busy_state['value']) * 0.05
            progress.setValue(int(busy_state['value']))

        progress_timer.timeout.connect(advance_progress)

        def busy_update(text, ceiling):
            hint.setText(text)
            busy_state['ceiling'] = ceiling

        def busy_begin(text, ceiling):
            busy_state['jobs'] += 1
            busy_state['generation'] += 1
            if busy_state['jobs'] == 1:
                busy_state['value'] = 0.0
                progress.setValue(0)
                progress.show()
                progress_timer.start()
            busy_update(text, ceiling)

        def busy_end():
            busy_state['jobs'] = max(0, busy_state['jobs'] - 1)
            if busy_state['jobs']:
                return
            progress_timer.stop()
            progress.setValue(100)
            generation = busy_state['generation']

            def finish():
                if busy_state['jobs'] == 0 and busy_state['generation'] == generation:
                    progress.hide()
                    hint.setText(hint_text)

            QTimer.singleShot(350, finish)

        def mark_busy(session_id, chip, text):
            state['busy'][session_id] = (chip, text)
            card = state['cards'].get(session_id)
            if card is not None:
                getattr(card, chip).set_state('busy', text)

        def clear_busy(session_id):
            state['busy'].pop(session_id, None)

        # Rename / delete / transcribe / summarize refresh the list in place;
        # an upload also brings its new card into view.
        dialog._reload_sessions = reload
        dialog._focus_session = focus_session
        dialog._busy_begin = busy_begin
        dialog._busy_update = busy_update
        dialog._busy_end = busy_end
        dialog._mark_busy = mark_busy
        dialog._clear_busy = clear_busy
        dialog._card_for = lambda session_id: state['cards'].get(session_id)

        def on_finished(_result):
            live_timer.stop()
            self._all_sessions_window_size = dialog.size()
            if self._all_sessions_dialog is dialog:
                self._all_sessions_dialog = None

        dialog.finished.connect(on_finished)

        reload()
        live_timer.start()
        search.setFocus()
        dialog.exec()

    def _build_session_actions_menu(self, session: dict, card, dialog: QDialog, live_state) -> QMenu:
        """Build the "•••" menu of a session card in the All Sessions window.

        Processing and deleting are disabled while the session is still being
        recorded - there is no finished audio to work on yet.
        """
        session_id = session['id']
        session_name = session['name']
        trans_ready = session['transcription_status'] == 'transcribed'
        sum_ready = session['summary_status'] == 'summarized'
        is_live = live_state is not None

        menu = QMenu(card)
        menu.setStyleSheet(self._ALL_SESSIONS_MENU_QSS)

        def run_step(chip, busy_text, runner, **extra):
            # Show progress on the card. runner() submits a background job
            # and returns at once; the chip stays busy until the job's own
            # callback refreshes this dialog with the outcome.
            chip.set_state('busy', busy_text)
            runner(session_id, None, on_done=lambda: self._refresh_all_sessions_window(dialog),
                   **extra)

        if not trans_ready:
            action = menu.addAction(
                "Transcribe" if not is_live else "Transcribe (after recording stops)",
                lambda: run_step(card.transcript_chip, "Transcribing", self._run_transcription,
                                 dialog=dialog),
            )
            has_audio = is_live or self.session_manager.session_has_audio(session_id)
            action.setEnabled(not is_live and has_audio)
            if not has_audio:
                action.setToolTip(AUDIO_REMOVED)
                menu.setToolTipsVisible(True)
        elif not sum_ready:
            action = menu.addAction(
                "Summarize" if not is_live else "Summarize (after recording stops)",
                lambda: run_step(card.summary_chip, "Summarizing", self._run_summarization),
            )
            action.setEnabled(not is_live)
        if session.get('origin') != 'text':  # an inserted transcript has no audio
            self._add_diarization_action(menu, session, dialog, is_live, trans_ready)
            self._add_keep_audio_action(menu, session)
        if sum_ready:
            menu.addAction("View summary",
                           lambda: self._show_summary_by_session_id(session_id, session_name))
        menu.addAction("View screenshots",
                       lambda: self._show_screenshots_by_session_id(session_id, session_name))
        try:
            document_count = self.session_manager.db.count_session_documents(session_id)
        except Exception:
            document_count = 0
        menu.addAction(
            f"Documents ({document_count})…" if document_count else "Documents…",
            lambda: self._open_session_documents(session_id, session_name, dialog))
        if trans_ready:  # BU198
            menu.addAction("Action items…",
                           lambda: self._open_action_items(session_id, session_name, dialog))
        if trans_ready:  # BU199
            menu.addAction("Study…", lambda: self._open_study(session_id=session_id))
        menu.addAction("Export…", lambda: self._export_session(session, dialog))
        self._add_folder_actions(menu, session, dialog)  # BU190
        menu.addAction("Rename…",
                       lambda: self._rename_session_from_dialog(session_id, session_name, dialog))
        # STATUS_PROCESSING: startup repair (SessionManager._recover_after_restart)
        # now flips a session left mid-finalize back to 'stopped', but a
        # session can still show 'processing' for a moment before that repair
        # runs - kept resumable defensively, matching resume_stopped_session.
        if not is_live and session.get('origin') != 'text' and session.get('status') in (
            Session.STATUS_STOPPED, Session.STATUS_PAUSED,
            Session.STATUS_COMPLETED, Session.STATUS_PROCESSING,
        ):
            other_live = self._live_session_state()
            resume_action = menu.addAction(
                "Resume" if not other_live else "Resume (stop current session first)",
                lambda: self._resume_session_from_all_sessions(session_id, dialog),
            )
            resume_action.setEnabled(other_live is None)
        menu.addSeparator()
        delete_action = menu.addAction(
            "Delete session" if not is_live else "Delete (stop recording first)",
            lambda: self._delete_from_all_sessions(session_id, dialog),
        )
        delete_action.setEnabled(not is_live)
        return menu

    def _add_keep_audio_action(self, menu, session):
        action = menu.addAction("Always keep this session's audio")
        action.setCheckable(True)
        action.setChecked(bool(session.get("keep_audio")))
        action.setEnabled(not session.get("audio_removed_at"))

        def toggle(checked):
            try:
                if self.session_manager.set_keep_audio(session["id"], checked):
                    self._refresh_audio_retention_cards()
                    return
            except Exception:
                logger.exception("Could not save the audio pin")
            action.setChecked(not checked)
            self._on_status_update("Could not change whether this session keeps audio. "
                                   "Refresh All Sessions and try again.", is_error=True)

        action.triggered.connect(toggle)

    def _refresh_audio_retention_cards(self):
        if hasattr(self, 'sessions_explorer'):
            self.sessions_explorer.reload()
        if self._all_sessions_dialog is not None:
            self._refresh_all_sessions_window(self._all_sessions_dialog)

    def _file_new_session(self, folder_id: Optional[int]):
        """File the session the Start pop-up just started, and remember the
        folder as the default for the next one."""
        self._set_preference("new_session_folder_id", folder_id)
        session = self.session_manager.get_active_session() if self.session_manager else None
        if session is None or folder_id is None:
            return
        try:
            self.session_manager.db.set_session_folder(session.id, folder_id)
        except Exception as e:
            logger.warning(f"Could not file session {session.id} in folder {folder_id}: {e}")
            self._on_status_update("The session started, but it could not be added to the folder. "
                                   "Move it from All Sessions.", is_error=True)

    def _create_and_move(self, session_id: int, dialog):
        folder_id = self._create_folder(dialog)
        if folder_id is not None:
            self._move_session_to_folder(session_id, folder_id, dialog)

    def _rename_session_from_dialog(self, session_id: int, old_name: str, dialog: QDialog):
        """Prompt for a new session name and persist it."""
        new_name, ok = QInputDialog.getText(
            dialog, "Rename Session", "Session name:", text=old_name
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return
        try:
            self.session_manager.db.update_session(session_id, name=new_name)
            logger.info(f"Renamed session {session_id} to '{new_name}'")
            self._refresh_session_completer()
            self._refresh_all_sessions_window(dialog)
        except Exception as e:
            logger.error(f"Failed to rename session: {e}")
            self._on_status_update(f"Error renaming session: {e}", is_error=True)

    def _delete_from_all_sessions(self, session_id: int, dialog: QDialog):
        """Delete a session from the All Sessions window and refresh it."""
        if self._delete_session_by_id(session_id):
            self._refresh_all_sessions_window(dialog)

    def _resume_session_from_all_sessions(self, session_id: int, dialog: QDialog):
        """Resume recording from the All Sessions card and close the dialog."""
        if self._resume_existing_session(session_id):
            self._refresh_all_sessions_window(dialog)
            dialog.close()

    def _resume_existing_session(self, session_id: int) -> bool:
        """Continue recording into the existing session."""
        try:
            self._cancel_session_playback()
            session = self.session_manager.resume_stopped_session(session_id)
            if not session:
                return False

            self._clear_transcription_view()
            self._selected_session_id = session.id
            self.scope_combo.setCurrentIndex(0)  # "Specific Session"
            self.session_search_input.setText(session.name)
            self._search_input_shows_session = True
            self._update_scope_label()
            self._load_session_transcripts_for_current_session(allow_live=True)

            self._update_ui_state()
            self._on_status_update(f"Session '{session.name}' resumed")
            return True
        except Exception as e:
            logger.error(f"Failed to resume session: {e}")
            self._on_status_update(f"Error resuming session: {e}", is_error=True)
            return False

    def _refresh_all_sessions_window(self, dialog):
        """Rebuild the All Sessions card list in place."""
        reload = getattr(dialog, '_reload_sessions', None)
        if reload is not None:
            reload()
