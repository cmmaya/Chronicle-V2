"""Main workspace navigation, deliberately independent of live capture."""
from datetime import datetime
from PySide6.QtGui import QPainter, QColor, QPixmap, QIcon
from .. import theme
from ... import paths
import re
from ..pixel_widgets import PixelPanel
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QInputDialog, QSplitter


def semantic_icon(filename, role="text"):
    """Reuse shipped sans-serif icons with the current readable text colour."""
    from PySide6.QtSvg import QSvgRenderer
    path = paths.asset_path("themes", "boring_corporate", "icons", filename)
    if not path.is_file():
        return None
    source = re.sub(r"#[0-9A-Fa-f]{6}\b", theme.semantic(role), path.read_text())
    renderer = QSvgRenderer(source.encode())
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class WorkspaceSidebar(PixelPanel):
    """Flat semantic navigation surface, retaining pane focus signals."""
    def paintEvent(self, event):
        if theme.is_pixel():
            return super().paintEvent(event)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.semantic("workspace_sidebar")))


class WorkspaceNavigation:
    def _home_greeting(self):
        name = self._get_preference("home_display_name", "").strip()
        greeting = self._get_preference("home_greeting", "how should we start exploring?").strip()
        return f"Hi {name}, {greeting}" if name else f"Hi, {greeting}"

    def _refresh_home_greeting(self):
        if hasattr(self, '_empty_chat_heading'):
            self._empty_chat_heading.setText(self._home_greeting())

    def _set_chat_calendar_occurrences(self, occurrences):
        """Display provider-supplied (occurrence, can_start) pairs in Chat."""
        from .calendar_session import CalendarSessionActions

        layout = self.chat_calendar.layout()
        while layout.count():
            widget = layout.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for event, can_start in occurrences:
            layout.addWidget(CalendarSessionActions(self, event, can_start=can_start))
        self.chat_calendar.setVisible(layout.count() > 0 and self._chat_is_empty())

    # ------------------------------------------------------------ agenda (BU247)

    def _init_chat_agenda(self, layout, banner_layout):
        """Add the agenda under the composer and the reminder banner above the
        workspace; refresh both every 30 seconds from the calendar cache."""
        from .agenda import AgendaPanel, ReminderBanner
        from ...calendar_sync.agenda import ReminderTracker

        self.chat_agenda = AgendaPanel(self)
        # Right under Record / Import / Search sessions when the home row exists.
        actions = getattr(self, 'home_actions', None)
        at = layout.indexOf(actions) if actions is not None else -1
        if at >= 0:
            layout.insertWidget(at + 1, self.chat_agenda)
        else:
            layout.addWidget(self.chat_agenda)
        self.calendar_banner = ReminderBanner(self)
        banner_layout.addWidget(self.calendar_banner)
        self._reminders = ReminderTracker()
        self._agenda_timer = QTimer(self)
        self._agenda_timer.setInterval(30_000)
        self._agenda_timer.timeout.connect(self._refresh_chat_agenda)
        self._agenda_timer.start()
        # One early pass picks up the first background fetch.
        QTimer.singleShot(3_000, self._refresh_chat_agenda)
        self._refresh_chat_agenda()

    def _agenda_now(self):
        return datetime.now().astimezone()

    def _agenda_providers(self):
        from ...calendar_sync.agenda import providers_for
        return providers_for(self._read_preferences())

    def _refresh_chat_agenda(self, fetch=True):
        """Rebuild the agenda from cached events; ``fetch`` starts a
        background refresh (at most every few minutes). Never blocks."""
        if (not hasattr(self, 'chat_agenda')
                or getattr(self, 'session_manager', None) is None):
            # Widgets are constructed before the session database is ready.
            return
        from ...calendar_sync.agenda import build_agenda
        now = self._agenda_now()
        try:
            providers = self._agenda_providers()
            agenda = build_agenda(providers, now, self.chat_agenda.days(), refresh=fetch)
            week = agenda if self.chat_agenda.expanded else \
                build_agenda(providers, now, 1, refresh=False)
        except Exception as error:  # noqa: BLE001 - the agenda never breaks Chat
            import logging
            logging.getLogger(__name__).warning('Agenda refresh failed: %s', type(error).__name__)
            return
        self.chat_agenda.set_agenda(agenda, now)
        self.chat_agenda.setVisible(self._chat_is_empty() and agenda.state != 'off')
        self._reminders.lead = self._brief_lead()
        due = self._reminders.due(week, now)
        if due:
            self.calendar_banner.show_items(due, now, self._brief_for(due[0].event))

    def _brief_lead(self):
        """BU201: the reminder comes "lead time" minutes early while briefs are on."""
        from datetime import timedelta
        from ...assistant import brief
        from ...calendar_sync.agenda import REMINDER_LEAD
        settings = brief.read_settings(self._read_preferences())
        return timedelta(minutes=settings['lead_minutes']) if settings['enabled'] else REMINDER_LEAD

    def _brief_for(self, event):
        try:
            from ...assistant import brief
            return brief.brief_for(self.session_manager.db, event, self._read_preferences())
        except Exception as error:  # noqa: BLE001 - a brief never breaks the reminder
            import logging
            logging.getLogger(__name__).warning('Brief failed: %s', type(error).__name__)
            return None

    def _build_sessions_workspace(self):
        from .sessions import SessionsExplorer
        self.sessions_explorer = SessionsExplorer(self)
        # Keep these public widget references for navigation integrations.
        self.workspace_session_search = self.sessions_explorer.search
        self.workspace_sessions = self.sessions_explorer.items
        return self.sessions_explorer

    def _refresh_workspace_sessions(self, *_):
        if self.sessions_explorer._opened_session:
            self.sessions_explorer.reset()
        else:
            self.sessions_explorer.reload()

    def _show_workspace(self, name):
        if not hasattr(self, 'workspace_stack'):
            return
        if name == 'sessions' and getattr(self, '_workspace_name', 'chat') != 'sessions':
            self._chat_right_visible = not self.right_shell.isHidden()
            self._refresh_workspace_sessions()
        overview = getattr(self, 'session_overview', None)
        if overview is not None and name != 'overview':
            overview.release_notes()
        self._workspace_name = name
        if name == 'overview' and overview is not None:
            self.workspace_stack.setCurrentWidget(overview)
        else:
            self.workspace_stack.setCurrentIndex(1 if name == 'sessions' else 0)
        self.chat_workspace_button.setChecked(name == 'chat')
        self.sessions_workspace_button.setChecked(name in ('sessions', 'overview'))
        # Keep the original widgets alive: no reconstruction, scope change, draft,
        # scroll reset or splitter movement on a round trip.
        if not hasattr(self, 'dock_workspace'):
            self.right_shell.setVisible(name == 'chat' and getattr(
                self, '_chat_right_visible', not self.right_shell.isHidden()))
        self._refresh_recording_indicator()

    def _open_session_overview(self, sid):
        from .overview import SessionOverview
        # Scoping to the session would auto-split Chat; keep the layout the
        # user had so coming back to Chat shows the same view.
        dock = getattr(self, 'dock_workspace', None)
        layout = dock.state() if dock is not None else None
        self._select_session_by_id(sid)
        if dock is not None and dock.state()[0] != layout[0]:
            dock.restore(layout)
        old = getattr(self, 'session_overview', None)
        if old is not None and old.sid == sid:
            old.refresh()
        else:
            drafts = getattr(self, '_overview_drafts', {})
            self._overview_drafts = drafts
            if old is not None:
                drafts[old.sid] = old.composer.toPlainText()
                old.release_notes()
                self.workspace_stack.removeWidget(old)
                old.deleteLater()
            self.session_overview = SessionOverview(self, sid)
            self.session_overview.composer.setPlainText(drafts.get(sid, ''))
            self.workspace_stack.addWidget(self.session_overview)
        self._show_workspace('overview')

    def _session_playback_worker(self):
        worker = getattr(self, '_playback_worker', None)
        if worker is None:
            from PySide6.QtWidgets import QApplication
            from ...audio.playback import PlaybackWorker
            worker = self._playback_worker = PlaybackWorker()
            QApplication.instance().aboutToQuit.connect(worker.close)
        return worker

    def _create_session_playback(self):
        from ...audio.playback import SPEED_PREFERENCE
        from .playback import SessionPlayback

        return SessionPlayback(self._session_playback_worker,
                               self._get_preference(SPEED_PREFERENCE, 1.0),
                               self._capture_has_priority)

    def _capture_has_priority(self):
        manager = getattr(self, 'session_manager', None)
        session = manager.get_active_session() if manager is not None else None
        return session is not None and session.status in ('active', 'paused')

    def _playback_views(self):
        overview = getattr(self, 'session_overview', None)
        return (getattr(self, '_dock_playback', None), getattr(overview, 'playback', None))

    def _cancel_session_playback(self):
        for player in self._playback_views():
            if player is not None:
                player.cancel()
        worker = getattr(self, '_playback_worker', None)
        if worker is not None:
            worker.cancel()

    def _sync_dock_playback(self, session_id):
        player = getattr(self, '_dock_playback', None)
        manager = getattr(self, 'session_manager', None)
        if player is None or manager is None:
            return
        row = manager.db.get_session(session_id) if session_id is not None else None
        player.bind(session_id, row, self._capture_has_priority(),
                    lambda: manager._get_session_path(session_id))

    def _ask_workspace_session(self):
        item = self.workspace_sessions.currentItem()
        if item is None or item.data(Qt.UserRole) is None:
            return
        self._on_new_chat_clicked()
        self._switch_scope_to_specific(item.data(Qt.UserRole))
        self.question_input.setFocus()

    def _home_import(self):
        self._show_all_sessions_window()

    def _choose_study_folder(self):
        folders = [(self.scope_combo.itemText(i), i) for i in range(self.scope_combo.count())
                   if str(self.scope_combo.itemData(i)).startswith('folder:')]
        if not folders:
            self._on_status_update("Create a folder in Session details to study its sessions together.")
            self._show_all_sessions_window()
            return
        label, ok = QInputDialog.getItem(self, "Study a folder", "Scope", [x[0] for x in folders], 0, False)
        if ok:
            self.scope_combo.setCurrentIndex(dict(folders)[label])
            self.question_input.setFocus()

    def _refresh_recording_indicator(self):
        if not hasattr(self, 'recording_indicator'):
            return
        session = self.session_manager.get_active_session() if self.session_manager else None
        if session is None:
            text = ""
        else:
            status = str(session.status)
            started = getattr(session, 'start_time', None)
            elapsed = (datetime.now() - started).total_seconds() if isinstance(started, datetime) else 0
            state = "Paused" if status == 'paused' else "Recording" if status == 'active' else "Processing"
            text = f"{state} · {session.name} · {self._format_elapsed(elapsed)}"
        self.recording_indicator.setText(text)
        self.recording_indicator.setVisible(bool(text))
        dock = getattr(self, 'dock_workspace', None)
        player = getattr(self, '_dock_playback', None)
        if dock is not None and player is not None and player.isVisible():
            capturing = self._capture_has_priority()
            if player.capture_active != capturing:
                self._sync_dock_playback(dock.session_id)

    def _remember_chat_view(self):
        if not hasattr(self, 'question_input'):
            return
        if not hasattr(self, '_chat_view_states'):
            self._chat_view_states = {}
        if hasattr(self, 'dock_workspace'):
            dock = self.dock_workspace
            # Home temporarily shows Chat; keep the shared session arrangement.
            if dock.suspended:
                views, sizes = dock.suspended
                self._workspace_dock_state = (list(views), list(sizes), None)
            elif dock.session_id is not None:
                self._workspace_dock_state = dock.state()
        self._chat_view_states[self._current_conversation_id] = (
            self.question_input.toPlainText(), self._answer_scroll_area.verticalScrollBar().value(),
            getattr(self, '_answer_autoscroll', False),
            [(splitter, splitter.saveState()) for splitter in self.findChildren(QSplitter)
             if splitter is not getattr(getattr(self, 'dock_workspace', None), 'splitter', None)])

    def _restore_chat_view(self, conversation_id):
        draft, scroll, follow, splitters = getattr(self, '_chat_view_states', {}).get(
            conversation_id, ("", 0, False, []))
        if hasattr(self, 'dock_workspace'):
            state = getattr(self, '_workspace_dock_state', None)
            if state is not None:
                self.dock_workspace.restore(state)
        self.question_input.setPlainText(draft)
        self._answer_autoscroll = follow
        for splitter, state in splitters:
            splitter.restoreState(state)
        QTimer.singleShot(0, lambda: self._answer_scroll_area.verticalScrollBar().setValue(scroll))

    def _restore_chat_scope(self, conversation):
        session_id = conversation.get('session_id')
        if session_id is None:
            self._clear_scope()
        else:
            self._switch_scope_to_specific(session_id)

    def _sync_dock_session(self):
        dock = getattr(self, 'dock_workspace', None)
        if dock is None:
            return
        session_id = self._scoped_session_id()
        if not theme.is_pixel():
            name = self._session_name_for_id(session_id) if session_id is not None else ''
            self._scope_label.hide()
            self.scope_combo.setItemText(self.scope_combo.findData('current'), 'Current session')
            self.workspace_session_heading.setText(name or '')
            self.workspace_session_heading.setVisible(bool(name))
            field = getattr(self, '_workspace_session_date', None)
            if field is not None:
                selected = getattr(self, '_search_input_shows_session', False)
                session = self.session_manager.db.get_session(session_id) if selected and session_id is not None else None
                timestamp = session.get('start_time') if session else None
                if selected and name:
                    self.session_search_input.setText(name)
                    self.session_search_input.setCursorPosition(0)
                field.setText(datetime.fromtimestamp(timestamp).strftime('%b %d · %H:%M') if timestamp else '')
                field.setVisible(bool(timestamp))
            self.session_search_input.setPlaceholderText('Find a session…')
        if session_id is not None and not hasattr(self, '_workspace_notes'):
            from ..notepad import SessionNotepad
            self._workspace_notes = SessionNotepad(self.session_manager.db, self)
            self._workspace_notes.set_font_size(self._get_preference('notepad_font_size', 12))
            self._workspace_notes.timestamps = self._get_preference('notepad_timestamps', True)
            self._workspace_notes.screenshot_saved.connect(self._on_note_screenshot_saved)
            self._workspace_notes.font_size_requested.connect(
                lambda size: self._set_notepad_preference('notepad_font_size', size))
            if self._notepad is not None:
                self._workspace_notes.link_peer(self._notepad)
            if not theme.is_pixel():
                from ..ui_kit.editorial import ResponsiveActionRow, editorial_action, outline_icon

                notes = self._workspace_notes
                toolbar = QWidget(notes)
                notes.layout().removeItem(notes._actions)
                toolbar.setLayout(notes._actions)
                note_actions = (notes.screenshot_button, notes.undo_enhance_button, notes.enhance_button)
                for button in note_actions:
                    editorial_action(button)
                notes.screenshot_button.setIcon(semantic_icon("icon_camera.svg", "workspace_accent"))
                notes.screenshot_button.setIconSize(QSize(16, 16))
                notes.enhance_button.setIcon(outline_icon("sparkle", 14, "workspace_accent"))
                notes.enhance_button.setIconSize(QSize(14, 14))
                notes.layout().insertWidget(0, toolbar)
                notes._toolbar_reflow = ResponsiveActionRow(toolbar, notes._actions, (notes.status, *note_actions))
                notes.editor.setPlaceholderText("Take notes…")
                notes.setObjectName("WorkspaceNotepad")
                notes.setStyleSheet(theme.NATIVE_QSS + f"""
                    QWidget#WorkspaceNotepad QTextEdit {{ background: {theme.semantic('canvas')}; color: {theme.semantic('text')};
                        border: 1px solid {theme.semantic('workspace_edge')}; border-radius: 12px;
                        padding: 12px; }}
                    QWidget#WorkspaceNotepad QTextEdit:focus {{ border-color: {theme.semantic('focus')}; }}
                """)
            dock.add_notes(self._workspace_notes)
        notes = getattr(self, '_workspace_notes', None)
        if notes is not None:
            notes.set_session(session_id)
        self._sync_dock_playback(session_id)
        dock.set_session(session_id)

    def _prepare_reading_row(self, row, role, transcript=False):
        """Give rich text a pane-derived reading width, including short answers."""
        if theme.is_pixel():
            return
        from ..pixel_widgets import PixelBubble
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtWidgets import QSizePolicy

        scroll_area = self._transcription_scroll_area if transcript else self._answer_scroll_area
        reading_layout = self._transcription_layout if transcript else self._answer_layout

        class ReadingWidth(QObject):
            last_width = None

            def eventFilter(watcher, watched, event):
                if event.type() in (QEvent.Resize, QEvent.Show):
                    margins = reading_layout.contentsMargins()
                    available = scroll_area.viewport().width() - margins.left() - margins.right()
                    width = max(40, min(self._chat_bubble_width(role), available))
                    if role == 'user' and not transcript:
                        # Measure rendered text, including explicit line breaks.
                        # Reserve the bubble padding inside the pane width cap.
                        from PySide6.QtGui import QTextDocument
                        document = QTextDocument()
                        document.setHtml(bubble.label.text())
                        natural = max((bubble.label.fontMetrics().horizontalAdvance(line)
                                       for line in document.toPlainText().splitlines()), default=0)
                        width = min(width, max(40, natural + 48))
                    if width != watcher.last_width:
                        watcher.last_width = width
                        bubble.set_max_width(width)
                        bubble.setFixedWidth(width)
                        bubble.label.setMinimumWidth(0)
                return False

        bubble = row.findChild(PixelBubble)
        if bubble is None:
            return
        if role == 'user':
            bubble.variant = 'plain'
            bubble.setObjectName('WorkspaceQuestion')
            bubble.layout().setContentsMargins(16, theme.px('sm', 9), 16, theme.px('sm', 9))
            bubble.setAttribute(Qt.WA_StyledBackground, True)
            bubble.setStyleSheet(f"QWidget#WorkspaceQuestion {{ background: {theme.semantic('surface')}; border: none; border-radius: 18px; }}")
        aligned_row = bubble.parentWidget()
        aligned_row.layout().setAlignment(bubble, Qt.AlignRight if role == 'user' else Qt.Alignment())
        aligned_row.layout().setStretch(aligned_row.layout().indexOf(bubble), 0 if role == 'user' else 1)
        row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        watcher = ReadingWidth(row)
        row.installEventFilter(watcher)
        scroll_area.viewport().installEventFilter(watcher)
        row._reading_width = watcher
        watcher.eventFilter(row, QEvent(QEvent.Resize))
