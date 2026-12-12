"""Main workspace navigation, deliberately independent of live capture."""
from datetime import datetime
from PySide6.QtGui import QPainter, QColor, QPixmap, QIcon
from .. import theme
from ... import paths
import re
from ..pixel_widgets import PixelPanel
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QInputDialog, QSplitter


def semantic_icon(filename):
    """Reuse shipped sans-serif icons with the current readable text colour."""
    from PySide6.QtSvg import QSvgRenderer
    path = paths.asset_path("themes", "boring_corporate", "icons", filename)
    if not path.is_file():
        return None
    source = re.sub(r"#[0-9A-Fa-f]{6}\b", theme.semantic("text"), path.read_text())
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
        painter.fillRect(self.rect(), QColor(theme.semantic("navigation")))


class WorkspaceNavigation:
    def _home_greeting(self):
        name = self._get_preference("home_display_name", "").strip()
        greeting = self._get_preference("home_greeting", "how should we start exploring?").strip()
        return f"Hi {name}, {greeting}" if name else f"Hi, {greeting}"

    def _refresh_home_greeting(self):
        if hasattr(self, '_empty_chat_heading'):
            self._empty_chat_heading.setText(self._home_greeting())

    def _build_sessions_workspace(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        heading = QLabel("Sessions")
        heading.setStyleSheet("font-size: 21px; font-weight: 600;")
        layout.addWidget(heading)
        layout.addWidget(QLabel("Browse recordings without changing your conversation or live capture."))
        self.workspace_session_search = QLineEdit()
        self.workspace_session_search.setPlaceholderText("Search sessions")
        self.workspace_session_search.setAccessibleName("Search sessions")
        self.workspace_session_search.textChanged.connect(self._refresh_workspace_sessions)
        layout.addWidget(self.workspace_session_search)
        self.workspace_sessions = QListWidget()
        self.workspace_sessions.setAccessibleName("Sessions")
        layout.addWidget(self.workspace_sessions, 1)
        ask = QPushButton("Start a chat about selected session")
        ask.clicked.connect(self._ask_workspace_session)
        layout.addWidget(ask)
        # Retain the existing session tools until the explorer BU replaces them.
        tools = QPushButton("Session details and import…")
        tools.clicked.connect(self._show_all_sessions_window)
        layout.addWidget(tools)
        return page

    def _refresh_workspace_sessions(self, *_):
        selected = self.workspace_sessions.currentItem()
        selected_id = selected.data(Qt.UserRole) if selected else None
        self.workspace_sessions.clear()
        query = self.workspace_session_search.text().casefold()
        for session in self.session_manager.db.list_sessions():
            name = session.get('name') or "Unnamed session"
            if query not in name.casefold():
                continue
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, session['id'])
            self.workspace_sessions.addItem(item)
            if session['id'] == selected_id:
                self.workspace_sessions.setCurrentItem(item)
        if not self.workspace_sessions.count():
            item = QListWidgetItem("No matching sessions" if query else "No sessions yet — record or import one to begin.")
            item.setFlags(Qt.NoItemFlags)
            self.workspace_sessions.addItem(item)

    def _show_workspace(self, name):
        if not hasattr(self, 'workspace_stack'):
            return
        if name == 'sessions' and getattr(self, '_workspace_name', 'chat') != 'sessions':
            self._chat_right_visible = not self.right_shell.isHidden()
            self._refresh_workspace_sessions()
        self._workspace_name = name
        self.workspace_stack.setCurrentIndex(1 if name == 'sessions' else 0)
        self.chat_workspace_button.setChecked(name == 'chat')
        self.sessions_workspace_button.setChecked(name == 'sessions')
        # Keep the original widgets alive: no reconstruction, scope change, draft,
        # scroll reset or splitter movement on a round trip.
        self.right_shell.setVisible(name == 'chat' and getattr(
            self, '_chat_right_visible', not self.right_shell.isHidden()))
        self._refresh_recording_indicator()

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
            text = "Not recording"
        else:
            status = str(session.status)
            started = getattr(session, 'start_time', None)
            elapsed = (datetime.now() - started).total_seconds() if isinstance(started, datetime) else 0
            state = "Paused" if status == 'paused' else "Recording" if status == 'active' else "Processing"
            text = f"{state} · {session.name} · {self._format_elapsed(elapsed)}"
        self.recording_indicator.setText(text)

    def _remember_chat_view(self):
        if not hasattr(self, 'question_input'):
            return
        if not hasattr(self, '_chat_view_states'):
            self._chat_view_states = {}
        self._chat_view_states[self._current_conversation_id] = (
            self.question_input.toPlainText(), self._answer_scroll_area.verticalScrollBar().value(),
            getattr(self, '_answer_autoscroll', False),
            [(splitter, splitter.saveState()) for splitter in self.findChildren(QSplitter)])

    def _restore_chat_view(self, conversation_id):
        draft, scroll, follow, splitters = getattr(self, '_chat_view_states', {}).get(
            conversation_id, ("", 0, False, []))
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
