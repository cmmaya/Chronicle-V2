"""Sessions explorer; browsing state is independent from Chat and capture."""
from PySide6.QtCore import Qt, QSize, QTimer, QMimeData
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QToolButton, QListWidget, QListWidgetItem, QAbstractItemView, QButtonGroup,
    QComboBox, QMenu, QSizePolicy, QStackedWidget,
)
from .. import theme
from ... import paths
from ..ui_kit.editorial import outline_icon, quiet_action_qss


LAYOUT_PREF = 'sessions_explorer_layout'
SESSION_MIME = 'application/x-chronicle-session-id'


def matching_sessions(sessions, folder='all', name='', status='all', live=None):
    """Filter first, then pin actual capture only; stale DB active flags never pin."""
    needle = name.strip().casefold()
    visible = [s for s in sessions
               if (folder == 'all' or s.get('folder_id') == folder)
               and needle in (s.get('name') or 'Unnamed session').casefold()
               and (status != 'transcribed' or s.get('transcription_status') == 'transcribed')
               and (status != 'summarized' or s.get('summary_status') == 'summarized')]
    live_id = live[0] if live else None
    return sorted(visible, key=lambda s: (s['id'] == live_id, s.get('start_time') or 0, s['id']), reverse=True)


class SessionList(QListWidget):
    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSpacing(theme.px('sm', 6))
        self.setStyleSheet('QListWidget { border: none; background: transparent; } QListWidget::item { border: none; background: transparent; padding: 0px; margin: 0px; } QListWidget::item:selected { background: transparent; border: none; }')
        self.setAccessibleName('Sessions')

    def startDrag(self, _actions):
        item = self.currentItem()
        if item is None or item.data(Qt.UserRole) is None:
            return
        data = QMimeData()
        data.setData(SESSION_MIME, str(item.data(Qt.UserRole)).encode())
        drag = QDrag(self)
        drag.setMimeData(data)
        drag.exec(Qt.MoveAction)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.size_items()

    def size_items(self):
        cards = self.viewMode() == QListWidget.IconMode
        width = self.viewport().width() - 16
        columns = max(1, width // 320) if cards else 1
        width = max(180, width // columns - (12 if cards else 0))
        for i in range(self.count()):
            item = self.item(i)
            tile = self.itemWidget(item)
            if tile is not None:
                if cards:
                    height = max(224, tile.sizeHint().height())
                else:
                    height = max(96, tile.fontMetrics().height() * (4 if width < 390 else 3) + 36)
                    if not tile.progress.isHidden():
                        height += tile.progress.sizeHint().height() + 4
                    if not tile.speakers.isHidden():
                        height += tile.speakers.sizeHint().height() + 4
                item.setSizeHint(QSize(width, height))


class StatusLabel(QLabel):
    """Same job feedback interface as the existing session actions."""
    def __init__(self, label):
        super().__init__()
        self.label = label
        self.set_state('pending')

    def set_state(self, state, text=''):
        glyph = {'ready': '✓', 'pending': '○', 'busy': '…'}[state]
        self.setText(f'{glyph} {text or self.label}')
        self.setToolTip(text or f'{self.label}: {"ready" if state == "ready" else "not ready" if state == "pending" else "working"}')
        self.setStyleSheet(f'color: {theme.semantic("secondary")}; background: transparent; font-size: 12px;')


class SessionTile(QWidget):
    def __init__(self, explorer, session, cards, live_state):
        super().__init__()
        from ..pixel_widgets import PixelCardProgress
        self.explorer, self.session = explorer, session
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName('SessionTile')
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        outer = QVBoxLayout(self) if cards else QHBoxLayout(self)
        outer.setContentsMargins(16, 12 if cards else 8, 16, 12 if cards else 8)
        outer.setSpacing(8)
        layout = outer if cards else QVBoxLayout()
        if not cards:
            outer.addLayout(layout, 1)
        layout.setSpacing(theme.px('xs', 5))
        self.title = QLabel(session.get('name') or 'Unnamed session')
        self.title.setWordWrap(cards)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title.setMaximumHeight(48)
        self.title.setToolTip(self.title.text())
        self.title.setStyleSheet('font-size: 15px; font-weight: 600; background: transparent;')
        if live_state in ('recording', 'paused'):
            title_row = QHBoxLayout()
            title_row.setSpacing(8)
            self.record_dot = QLabel('●' if live_state == 'recording' else '❚❚')
            self.record_dot.setToolTip('Recording now' if live_state == 'recording' else 'Recording paused')
            self.record_dot.setAccessibleName(self.record_dot.toolTip())
            color = theme.semantic('error') if live_state == 'recording' else theme.semantic('secondary')
            self.record_dot.setStyleSheet(f'color: {color}; font-size: 13px; background: transparent;')
            title_row.addWidget(self.record_dot, 0, Qt.AlignVCenter)
            title_row.addWidget(self.title, 1)
            layout.addLayout(title_row)
        else:
            layout.addWidget(self.title)
        self.meta = QLabel()
        self.meta.setWordWrap(True)
        self.meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.meta.setStyleSheet(f'font-size: 12px; color: {theme.semantic("secondary")}; background: transparent;')
        layout.addWidget(self.meta)
        self.set_meta(explorer.host._session_card_meta(session, live_state))
        self.transcript_chip = StatusLabel('Transcribed' if session.get('transcription_status') == 'transcribed' else 'Transcript')
        self.summary_chip = StatusLabel('Summarized' if session.get('summary_status') == 'summarized' else 'Summary')
        self.transcript_chip.set_state('ready' if session.get('transcription_status') == 'transcribed' else 'pending')
        self.summary_chip.set_state('ready' if session.get('summary_status') == 'summarized' else 'pending')
        if session.get('audio_removed_at') and not live_state:
            self.transcript_chip.set_state('ready', 'Text only')
            self.transcript_chip.setToolTip('Audio removed by your retention setting; saved text remains available.')
        status = QHBoxLayout()
        status.addWidget(self.transcript_chip)
        status.addWidget(self.summary_chip)
        status.addStretch()
        layout.addLayout(status)
        self.speakers = QLabel()
        self.speakers.hide()
        layout.addWidget(self.speakers)
        self.progress = PixelCardProgress(self)
        layout.addWidget(self.progress)
        bottom = QHBoxLayout()
        folder = explorer.folder_names.get(session.get('folder_id'), '')
        tags = explorer.tags.get(session['id'], []) if explorer.host._get_preference('show_tags_on_cards', True) else []
        details = QLabel(('· ' if not cards and folder else '') + folder)
        details.setToolTip(details.text())
        details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        details.setStyleSheet(f'font-size: 12px; color: {theme.semantic("secondary")}; background: transparent;')
        if cards:
            bottom.addWidget(details, 1)
        elif details.text():
            status.addWidget(details, 1)
        if tags:
            chip = QToolButton()
            first = tags[0]['name']
            label = '#' + (first[:16] + '…' if len(first) > 16 else first)
            chip.setText(label if len(tags) == 1 else f'Tags ({len(tags)})')
            chip.setMaximumWidth(132)
            chip.setToolTip('Filter sessions by tag: ' + ', '.join(t['name'] for t in tags))
            chip.setAccessibleName('Filter sessions by tag')
            if len(tags) == 1:
                chip.clicked.connect(lambda: explorer.set_tag(tags[0]))
            else:
                menu = QMenu(chip)
                for tag in tags:
                    menu.addAction('#' + tag['name'], lambda t=tag: explorer.set_tag(t))
                chip.setMenu(menu)
                chip.setPopupMode(QToolButton.InstantPopup)
            (bottom if cards else status).addWidget(chip)
        self.open_button = QPushButton('Open')
        self.open_button.setAccessibleName(f'Open {self.title.text()}')
        self.open_button.clicked.connect(lambda: explorer.open_session(session['id']))
        bottom.addWidget(self.open_button)
        self.actions_button = QToolButton()
        self.actions_button.setIcon(outline_icon('more'))
        self.actions_button.setIconSize(QSize(14, 14))
        self.actions_button.setMinimumSize(32, 32)
        self.actions_button.setAccessibleName(f'Actions for {self.title.text()}')
        self.actions_button.setToolTip('Session actions and folder organisation')
        self.actions_button.clicked.connect(self.actions)
        bottom.addWidget(self.actions_button)
        if cards:
            layout.addStretch()
            layout.addLayout(bottom)
        else:
            outer.addLayout(bottom)
        from ..window import SessionDragFilter
        self.installEventFilter(SessionDragFilter(self, session['id']))
        self.set_selected(False)

    def actions(self):
        self.explorer.select(self.session['id'])
        live = self.explorer.live
        state = live[1] if live and live[0] == self.session['id'] else None
        menu = self.explorer.host._build_session_actions_menu(self.session, self, self.explorer, state)
        # The legacy menu carries a cached dark stylesheet; this explorer follows
        # the active application palette instead of copying that old surface.
        menu.setParent(self.explorer, menu.windowFlags())
        menu.setStyleSheet('')
        menu.exec(self.actions_button.mapToGlobal(self.actions_button.rect().bottomLeft()))
        menu.deleteLater()

    def set_selected(self, selected):
        self.setStyleSheet(f'QWidget#SessionTile {{ background: {theme.semantic("surface" if selected else "canvas")}; border: {2 if selected else 1}px solid {theme.semantic("focus" if selected else "border")}; border-radius: 9px; }}')

    def set_meta(self, text):
        day = self.explorer.host._session_day_label(self.session.get('start_time'))
        self.meta.setText(f'{day} · {text}')
        self.meta.setToolTip(self.meta.text())

    def set_speakers(self, count, error=None):
        self.speakers.setText(f'Speakers: {error or count}')
        self.speakers.setVisible(bool(count) or error is not None)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.explorer.select(self.session['id'])
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.explorer.open_session(self.session['id'])
        super().mouseDoubleClickEvent(event)


class SessionsExplorer(QWidget):
    def __init__(self, host):
        super().__init__()
        from ..window import FolderSidebar
        self.host = host
        self.folder = 'all'
        self.tag = None
        self.sessions, self.tags, self.folder_names, self.tiles = [], {}, {}, {}
        self.live = None
        self.busy = {}
        self._opened_session = False
        self._error = False
        self._pending_scroll = 0
        self.setObjectName('SessionsExplorer')
        self.setAttribute(Qt.WA_StyledBackground, True)
        chevron_name = "icon_chevron_down_dark.svg" if theme.active() == theme.DARK else "icon_chevron_down_light.svg"
        chevron = paths.asset_path("themes", "boring_corporate", "icons", chevron_name).as_posix()
        self.setStyleSheet(quiet_action_qss("QPushButton", "QToolButton", "QComboBox") + f"""
            QWidget#SessionsExplorer {{ background: {theme.semantic('canvas')}; }}
            QComboBox {{ padding-right: 24px; }}
            QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;
                width: 24px; border: none; }}
            QComboBox::down-arrow {{ image: url("{chevron}"); width: 14px;
                height: 14px; border: none; margin: 0; }}
            QPushButton::menu-indicator {{ image: url("{chevron}"); width: 14px;
                height: 14px; subcontrol-origin: padding; subcontrol-position: center right; }}
            QLineEdit {{ border: 1px solid {theme.semantic('border')};
                border-radius: 12px; padding: 6px 10px; }}
            QLineEdit:focus {{ border-color: {theme.semantic('focus')}; }}
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 16)
        outer.setSpacing(theme.px('md', 12))
        title_row = QHBoxLayout()
        title = QLabel('Sessions')
        title.setStyleSheet('font-size: 21px; font-weight: 600;')
        title_row.addWidget(title, 1)
        content = QPushButton('Search content…')
        content.setToolTip('Search transcripts, summaries and chats across all sessions, independently of these filters.')
        content.clicked.connect(lambda: host._open_search_dialog())
        title_row.addWidget(content)
        outer.addLayout(title_row)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search session names…')
        self.search.setAccessibleName('Search session names')
        self.search.setClearButtonEnabled(True)
        filters.addWidget(self.search, 1)
        self.status = QComboBox()
        self.status.setAccessibleName('Session status filter')
        self.status.setMinimumWidth(154)
        for label, key in [('All statuses', 'all'), ('Transcribed', 'transcribed'), ('Summarized', 'summarized')]:
            self.status.addItem(label, key)
        filters.addWidget(self.status)
        self.layouts = QButtonGroup(self)
        self.layouts.setExclusive(True)
        self.layout_buttons = {}
        layout_pref = host._get_preference(LAYOUT_PREF, 'list')
        for key, label in [('list', 'List'), ('cards', 'Cards')]:
            button = QPushButton(label)
            button.setMinimumWidth(64)
            button.setCheckable(True)
            button.setChecked(key == (layout_pref if layout_pref in ('list', 'cards') else 'list'))
            button.setToolTip(f'{label} layout — remembered for your next visit.')
            self.layouts.addButton(button)
            self.layout_buttons[key] = button
            button.clicked.connect(lambda _checked=False, k=key: self.set_layout(k))
            filters.addWidget(button)
        outer.addLayout(filters)
        self.tag_filter = QPushButton()
        self.tag_filter.setToolTip('Clear the tag filter and show all tags again.')
        self.tag_filter.hide()
        self.tag_filter.clicked.connect(lambda: self.set_tag(None))
        outer.addWidget(self.tag_filter, 0, Qt.AlignLeft)
        body = QHBoxLayout()
        folder_column = QVBoxLayout()
        folder_column.addWidget(QLabel('Folders'))
        self.folders = FolderSidebar()
        self.folders.setAccessibleName('Session folders')
        self.folders.setStyleSheet(theme.NATIVE_QSS + f'''
            QListWidget {{ background: {theme.semantic('surface')}; border: none; border-radius: 12px; }}
            QListWidget::item {{ background: transparent; color: {theme.semantic('text')};
                border: 1px solid transparent; border-radius: 12px; padding: 7px 9px; }}
            QListWidget::item:hover {{ background: {theme.semantic('hover')}; }}
            QListWidget::item:selected {{ background: {theme.semantic('workspace_chat_strip')};
                color: {theme.semantic('workspace_accent')}; }}
            QListWidget::item:focus {{ border-color: {theme.semantic('focus')}; }}
        ''')
        self.folders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.folders.setTextElideMode(Qt.ElideRight)
        self.folders.setMinimumWidth(164)
        self.folders.setMaximumWidth(208)
        folder_column.addWidget(self.folders, 1)
        new = QPushButton('+ New folder')
        new.clicked.connect(self.new_folder)
        folder_column.addWidget(new)
        body.addLayout(folder_column)
        results = QVBoxLayout()
        self.count = QLabel()
        results.addWidget(self.count)
        self.items = SessionList()
        self.results_stack = QStackedWidget()
        self.results_stack.addWidget(self.items)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignCenter)
        self.results_stack.addWidget(self.message)
        results.addWidget(self.results_stack, 1)
        body.addLayout(results, 1)
        outer.addLayout(body, 1)
        footer = QHBoxLayout()
        self.hint = QLabel('Open a session or use its actions menu. Drag sessions into folders.')
        self.hint.setWordWrap(True)
        footer.addWidget(self.hint, 1)
        import_button = QPushButton('Import…')
        import_menu = QMenu(import_button)
        import_menu.addAction('Audio recording…', lambda: host._upload_audio_from_all_sessions(self))
        import_menu.addAction('Text transcript…', lambda: host._upload_transcript_from_all_sessions(self))
        import_button.setMenu(import_menu)
        import_button.setStyleSheet("QPushButton { padding-right: 26px; }")
        footer.addWidget(import_button)
        tools = QPushButton('Folder tools…')
        menu = QMenu(tools)
        menu.addAction('Manage folders…', lambda: host._manage_folders_dialog(self))
        menu.addAction('Export folder…', lambda: host._export_folder(self))
        menu.addAction('Study folder…', lambda: host._study_folder(self))
        menu.addAction('Open action items', lambda: host._open_action_items(None, '', self))
        tools.setMenu(menu)
        tools.setStyleSheet("QPushButton { padding-right: 26px; }")
        footer.addWidget(tools)
        outer.addLayout(footer)
        self.search.textChanged.connect(self.render)
        self.status.currentIndexChanged.connect(self.render)
        self.folders.currentItemChanged.connect(self.folder_changed)
        self.folders.session_dropped.connect(lambda sid, fid: host._move_session_to_folder(sid, fid, self))
        self.folders.customContextMenuRequested.connect(lambda pos: host._folder_context_menu(self.folders, pos, self))
        self.items.currentItemChanged.connect(self.selection_changed)
        self.items.itemActivated.connect(lambda item: self.open_session(item.data(Qt.UserRole)))
        self.items.setContextMenuPolicy(Qt.CustomContextMenu)
        self.items.customContextMenuRequested.connect(self.context_menu)
        self.search.returnPressed.connect(self.open_first)
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setSingleShot(True)
        self.scroll_timer.timeout.connect(self._restore_scroll)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.set_layout(layout_pref, persist=False)

    def set_layout(self, key, persist=True):
        key = key if key in ('list', 'cards') else 'list'
        self.layout_buttons[key].setChecked(True)
        self.items.setViewMode(QListWidget.IconMode if key == 'cards' else QListWidget.ListMode)
        self.items.setFlow(QListWidget.LeftToRight if key == 'cards' else QListWidget.TopToBottom)
        self.items.setWrapping(key == 'cards')
        self.items.setGridSize(QSize())
        if persist:
            self.host._set_preference(LAYOUT_PREF, key)
        self.render()

    def reset(self):
        """Returning from an opened session starts fresh, retaining only layout."""
        self.folder = 'all'
        self.tag = None
        self.tag_filter.hide()
        self.search.blockSignals(True)
        self.status.blockSignals(True)
        self.search.clear()
        self.status.setCurrentIndex(0)
        self.search.blockSignals(False)
        self.status.blockSignals(False)
        self._opened_session = False
        self.reload()
        self.items.clearSelection()
        self.items.setCurrentRow(-1)
        self._pending_scroll = 0
        self.items.verticalScrollBar().setValue(0)

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def reload(self):
        from ..window import fill_folder_sidebar
        try:
            self.sessions = self.host._load_sessions_for_browser()
            self.tags = self.host._session_tag_map()
            folders = list(self.host._list_folders())
        except Exception:
            # Keep existing rows available on a temporary database error.
            self._error = True
            self.message.setText('Couldn’t refresh sessions. Switch back to Sessions to try again.')
            if not self.tiles:
                self.results_stack.setCurrentIndex(1)
            self.hint.setText(self.message.text())
            return
        self._error = False
        self.live = self.host._live_session_state()
        self.folder_names = {f['id']: f['name'] for f in folders}
        self.folder = fill_folder_sidebar(self.folders, folders, self.sessions, self.folder, include_unfiled=False)
        # Colour swatches remain; plain names avoid missing emoji font glyphs.
        counts = {}
        for session in self.sessions:
            fid = session.get('folder_id')
            counts[fid] = counts.get(fid, 0) + 1
        for i in range(1, self.folders.count()):
            item = self.folders.item(i)
            fid = item.data(Qt.UserRole)
            item.setText(f'{self.folder_names[fid]} ({counts.get(fid, 0)})')
        self.render()

    _reload_sessions = reload

    def render(self, *_):
        selected = self.items.currentItem()
        sid = selected.data(Qt.UserRole) if selected else None
        scroll = self.items.verticalScrollBar().value()
        self.items.clear()
        self.tiles = {}
        candidates = self.sessions if self.tag is None else [s for s in self.sessions if self.tag['id'] in {t['id'] for t in self.tags.get(s['id'], [])}]
        visible = matching_sessions(candidates, self.folder, self.search.text(), self.status.currentData(), self.live)
        self.count.setText(f'{len(visible)} of {len(self.sessions)} sessions')
        cards = self.layout_buttons['cards'].isChecked()
        for session in visible:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, session['id'])
            live_state = self.live[1] if self.live and self.live[0] == session['id'] else None
            item.setTextAlignment(Qt.AlignLeft)
            item.setData(Qt.AccessibleTextRole, f'{session["name"]} · {live_state or session.get("transcription_status", "none")}')
            self.items.addItem(item)
            tile = SessionTile(self, session, cards, live_state)
            self.items.setItemWidget(item, tile)
            self.tiles[session['id']] = tile
            if session['id'] == sid:
                self.items.setCurrentItem(item)
            if hasattr(self.host.session_manager, 'processing_progress'):
                self.host._apply_light_card_state(tile, session['id'])
            if hasattr(self.host.session_manager, 'is_diarizing'):
                self.host._apply_diarization_card_state(tile, session)
            tile.progress.done.connect(lambda s=session['id']: self.host._on_diarization_strip_done(s))
            busy = self.busy.get(session['id'])
            if busy:
                getattr(tile, busy[0]).set_state('busy', busy[1])
        self.items.size_items()
        if not visible:
            self.message.setText('No matching sessions. Clear the name or status filter, or choose All sessions.' if self.sessions else 'No sessions yet. Start a recording or import one to begin.')
        self.results_stack.setCurrentIndex(0 if visible else 1)
        self._pending_scroll = scroll
        self.scroll_timer.start(0)

    def _restore_scroll(self):
        self.items.verticalScrollBar().setValue(self._pending_scroll)

    def set_tag(self, tag):
        self.tag = tag
        self.tag_filter.setText(f"#{tag['name']} × Clear tag" if tag else '')
        self.tag_filter.setVisible(tag is not None)
        self.render()
        self._pending_scroll = 0
        self.items.verticalScrollBar().setValue(0)

    def folder_changed(self, item, _previous):
        if item is not None:
            self.folder = item.data(Qt.UserRole)
            self.render()
            self._pending_scroll = 0
            self.items.verticalScrollBar().setValue(0)

    def selection_changed(self, item, previous):
        for candidate, selected in ((previous, False), (item, True)):
            if candidate is not None:
                tile = self.tiles.get(candidate.data(Qt.UserRole))
                if tile:
                    tile.set_selected(selected)

    def select(self, sid):
        for i in range(self.items.count()):
            if self.items.item(i).data(Qt.UserRole) == sid:
                self.items.setCurrentRow(i)
                self.items.setFocus()
                return

    def context_menu(self, pos):
        item = self.items.itemAt(pos)
        if item:
            tile = self.tiles.get(item.data(Qt.UserRole))
            if tile:
                tile.actions()

    def open_first(self):
        item = self.items.currentItem() or self.items.item(0)
        if item:
            self.open_session(item.data(Qt.UserRole))

    def open_session(self, sid):
        if sid is None:
            return
        self._opened_session = True
        self.host._open_session_overview(sid)

    def close(self):
        # Existing Resume workflow closes its browser after resuming capture.
        self.host._show_workspace('chat')
        return True

    def new_folder(self):
        fid = self.host._create_folder(self)
        if fid is not None:
            self.folder = fid
            self.reload()

    def _focus_session(self, sid):
        self.reset()
        self.select(sid)
        item = self.items.currentItem()
        if item:
            self.items.scrollToItem(item)
        return self.tiles.get(sid)

    def _card_for(self, sid):
        return self.tiles.get(sid)

    def _mark_busy(self, sid, chip, text):
        self.busy[sid] = (chip, text)
        tile = self.tiles.get(sid)
        if tile:
            getattr(tile, chip).set_state('busy', text)

    def _clear_busy(self, sid):
        self.busy.pop(sid, None)

    def _busy_begin(self, text, _ceiling):
        self.hint.setText(text)

    def _busy_update(self, text, _ceiling):
        self.hint.setText(text)

    def _busy_end(self):
        self.hint.setText('Open a session or use its actions menu. Drag sessions into folders.')

    def tick(self):
        if self.host._live_session_state() != self.live:
            self.reload()
            return
        for sid, tile in self.tiles.items():
            if hasattr(self.host.session_manager, 'processing_progress'):
                self.host._apply_light_card_state(tile, sid)
            if self.live and sid == self.live[0]:
                tile.set_meta(self.host._session_card_meta(tile.session, self.live[1]))
