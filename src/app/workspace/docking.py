"""Draggable workspace panes with a full-width top drop target."""
from PySide6.QtCore import QEvent, Qt, QMimeData, QPoint, QRect
from PySide6.QtGui import QDrag, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTabBar,
                              QSplitter, QLabel, QApplication)
from .. import theme

VIEWS = ('Chat', 'Notes', 'Transcript')
MIME = 'application/x-chronicle-workspace-view'


class ViewTabs(QTabBar):
    def __init__(self, dock, pane):
        super().__init__()
        self.dock, self.pane = dock, pane
        self.origin = None
        self.before_drag = None
        self.setExpanding(False)
        self.setDrawBase(False)
        if not theme.is_pixel():
            self._tab_style = theme.NATIVE_QSS + f"""
                QTabBar::tab {{ background: transparent; color: {theme.semantic('secondary')}; padding: 7px 14px; border: none; border-top-left-radius: 9px; border-top-right-radius: 9px; font-size: 14px; border-bottom: 2px solid transparent; }}
                QTabBar::tab:selected {{ background: {theme.semantic('canvas')}; color: {theme.semantic('text')}; font-weight: 600; border-bottom: 3px solid {theme.semantic('workspace_accent')}; }}
                QTabBar::tab:hover {{ background: {theme.semantic('hover')}; }}
                QTabBar::tab:disabled {{ color: {theme.semantic('disabled_text')}; }}
                QTabBar:focus {{ border: 2px solid {theme.semantic('focus')}; }}
            """
        self.setAccessibleName(f'Pane {pane + 1} views')
        self.setToolTip('Drag a tab to either side to split, or to the top for a single view.')
        for view in VIEWS:
            self.addTab(view)
        self.currentChanged.connect(lambda i: dock.select(pane, VIEWS[i]))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_corner()

    def place_corner(self):
        corner = getattr(self, 'corner', None)
        if corner is not None:
            size = corner.sizeHint()
            corner.setGeometry(self.width() - corner.width() - 12,
                               max(0, (self.height() - size.height()) // 2),
                               corner.width(), size.height())
            corner.raise_()

    def set_strip(self, role):
        if not hasattr(self, "_tab_style"):
            return
        self.setStyleSheet(self._tab_style + f"""
            QTabBar {{ background: {theme.semantic(role)}; border-top-left-radius: 15px;
                border-top-right-radius: 15px; padding: 3px 9px 0; }}
        """)

    def mousePressEvent(self, event):
        self.before_drag = self.dock.state()
        self.origin = event.position().toPoint() if event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def _clear_press(self):
        self.origin = None
        self.before_drag = None

    def mouseReleaseEvent(self, event):
        self._clear_press()
        super().mouseReleaseEvent(event)

    def event(self, event):
        if event.type() in (QEvent.Hide, QEvent.UngrabMouse, QEvent.WindowDeactivate):
            self._clear_press()
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.origin is not None:
            self._clear_press()
            event.accept()
        else:
            super().keyPressEvent(event)

    def mouseMoveEvent(self, event):
        if (self.origin is not None and event.buttons() & Qt.LeftButton
                and (event.position().toPoint() - self.origin).manhattanLength()
                >= QApplication.startDragDistance()):
            index = self.tabAt(self.origin)
            previous = self.before_drag
            self._clear_press()
            if index < 0 or not self.isTabEnabled(index):
                return
            # The native drag takes the real button release. Finish the tab
            # bar's own press first, without touching any application cursor.
            release = QMouseEvent(QEvent.MouseButtonRelease, event.position(),
                                  event.globalPosition(), Qt.LeftButton, Qt.NoButton,
                                  event.modifiers())
            super().mouseReleaseEvent(release)
            if previous is not None:
                self.dock.restore(previous)
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(MIME, VIEWS[index].encode())
            drag.setMimeData(mime)
            self.dock.drag_view = VIEWS[index]
            try:
                drag.exec(Qt.MoveAction)
            finally:
                self.dock.cancel_preview()
                self.dock.drag_view = None
        else:
            super().mouseMoveEvent(event)


class DockWorkspace(QWidget):
    """Widgets move between hosts; layout changes never reconstruct their contents."""
    def __init__(self, chat, transcript, parent=None):
        super().__init__(parent)
        self.widgets = {'Chat': chat, 'Transcript': transcript}
        self.views = ['Chat']
        self.session_id = None
        self.suspended = None
        self.drag_view = None
        self.preview_target = None
        self.setAcceptDrops(True)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        if not theme.is_pixel():
            self.splitter.setHandleWidth(12)
        self.panes, self.tabs, self.bodies = [], [], []
        self.parking = QWidget(self)
        self.parking.hide()
        for index in range(2):
            pane = QWidget()
            pane.setObjectName("WorkspaceReadingPane")
            if not theme.is_pixel():
                pane.setAttribute(Qt.WA_StyledBackground, True)
            pane.setMinimumWidth(300)
            layout = QVBoxLayout(pane)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            bar = QHBoxLayout()
            tabs = ViewTabs(self, index)
            bar.addWidget(tabs, 1)
            layout.addLayout(bar)
            body = QVBoxLayout()
            inset = 0 if theme.is_pixel() else 5
            body.setContentsMargins(inset, inset, inset, inset)
            layout.addLayout(body, 1)
            self.splitter.addWidget(pane)
            self.panes.append(pane)
            self.tabs.append(tabs)
            self.bodies.append(body)
        root.addWidget(self.splitter)
        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.preview.setStyleSheet(f'background: {theme.semantic("surface")}; color: {theme.semantic("text")}; border: 2px solid {theme.semantic("focus")}; font-size: 16px;')
        self.preview.hide()
        self.escape = QShortcut(QKeySequence('Escape'), self)
        self.escape.activated.connect(self.cancel_preview)
        self.escape.setEnabled(False)
        self.splitter.setSizes([1000, 1000])
        self.apply(['Chat'])

    def set_corner(self, widget):
        """Pin a small widget (the mute toggles) to the right end of the first pane's tab strip."""
        tabs = self.tabs[0]
        widget.setParent(tabs)
        tabs.corner = widget
        tabs.setMinimumHeight(widget.sizeHint().height() + 4)
        widget.show()
        tabs.place_corner()

    def add_notes(self, notes):
        self.widgets['Notes'] = notes
        notes.setParent(self.parking)
        self.refresh_tabs()

    def refresh_tabs(self):
        for pane, tabs in enumerate(self.tabs):
            tabs.blockSignals(True)
            for i, view in enumerate(VIEWS):
                is_chat = pane < len(self.views) and self.views[pane] == 'Chat'
                tabs.setTabVisible(i, len(self.views) == 1 or (view == 'Chat') == is_chat)
                tabs.setTabEnabled(i, view == 'Chat' or self.session_id is not None)
                tabs.setTabToolTip(i, 'Choose a session in Scope first.' if view != 'Chat' and self.session_id is None else f'Open {view}; drag to arrange panes')
            if pane < len(self.views):
                view = self.views[pane]
                tabs.setCurrentIndex(VIEWS.index(view))
                if not theme.is_pixel():
                    strip = "workspace_chat_strip" if view == "Chat" else "workspace_notes_strip"
                    tabs.set_strip(strip)
                    self.panes[pane].setStyleSheet(theme.NATIVE_QSS + f"""
                        QWidget#WorkspaceReadingPane {{ background: {theme.semantic('canvas')};
                            border: 1px solid {theme.semantic('workspace_edge')}; border-radius: {theme.RADIUS['card']}px; }}
                    """)
            tabs.blockSignals(False)

    def state(self):
        return (list(self.views), self.splitter.sizes(), self.suspended)

    def restore(self, state):
        views, sizes, suspended = state
        self.suspended = suspended
        if self.session_id is None and views != ['Chat']:
            self.suspended = (views, sizes)
            self.apply(['Chat'])
        else:
            self.apply(views, sizes)

    def set_session(self, session_id):
        if self.session_id == session_id:
            return
        previous_session = self.session_id
        self.session_id = session_id
        if session_id is None:
            self.suspended = (list(self.views), self.splitter.sizes())
            self.apply(['Chat'])
        elif self.suspended:
            views, sizes = self.suspended
            self.suspended = None
            self.apply(views, sizes)
        elif previous_session is None and self.views == ['Chat']:
            self.apply(['Chat', 'Notes'] if 'Notes' in self.widgets else ['Chat', 'Transcript'])
        self.refresh_tabs()

    def apply(self, views, sizes=None):
        if not views or len(views) > 2 or len(set(views)) != len(views):
            return False
        if any(v not in self.widgets or (v != 'Chat' and self.session_id is None) for v in views):
            return False
        # Split layouts retain Chat; a single view can show any available tab.
        if len(views) == 2 and 'Chat' not in views:
            views = ['Chat', views[0]]
        focus = QApplication.focusWidget()
        # Reparent only widgets whose host changes, keeping text cursors/scroll intact.
        for view, widget in self.widgets.items():
            target = self.panes[views.index(view)] if view in views else self.parking
            if widget.parentWidget() is not target:
                widget.setParent(target)
            if view in views:
                body = self.bodies[views.index(view)]
                if body.indexOf(widget) < 0:
                    body.addWidget(widget)
                widget.show()
            else:
                widget.hide()
        self.views = list(views)
        self.panes[1].setVisible(len(views) == 2)
        self.refresh_tabs()
        if sizes and len(views) == 2:
            self.splitter.setSizes(sizes)
        if focus is not None and focus.isVisible():
            focus.setFocus()
        return True

    def select(self, pane, view):
        if pane >= len(self.views):
            return
        if len(self.views) == 1:
            self.apply([view])
            return
        if view == 'Chat':
            return
        if self.views[pane] == 'Chat':
            self.apply(['Chat', view] if pane == 0 else [view, 'Chat'])
        else:
            views = list(self.views)
            views[pane] = view
            self.apply(views, self.splitter.sizes())

    def arrange(self, view, side='left', equal=True):
        if view not in self.widgets or (view != 'Chat' and self.session_id is None):
            return False
        if side == 'full':
            return self.apply([view])
        if view == 'Chat':
            other = next((v for v in self.views if v != 'Chat'), None)
            if other is None:
                return self.apply(['Chat'])
            return self.apply(['Chat', other] if side == 'left' else [other, 'Chat'], [1000, 1000])
        # Drop location only determines which side contains the reading pane.
        views = [view, 'Chat'] if side == 'left' else ['Chat', view]
        return self.apply(views, [1000, 1000])

    def target_at(self, point):
        if point.y() < 48:
            return ('full', True)
        return ('left' if point.x() < self.width() / 2 else 'right', True)

    def show_preview(self, point):
        self.escape.setEnabled(True)
        self.preview_target = self.target_at(point)
        side, equal = self.preview_target
        if side == 'full':
            rect = self.rect()
            label = f'{self.drag_view} · single view\nRelease to apply · Escape to cancel'
        else:
            other = next((v for v in self.views if v != self.drag_view), 'Chat')
            has_chat = self.drag_view == 'Chat' or other == 'Chat'
            fraction = .5 if equal or not has_chat else .7 if self.drag_view == 'Chat' else .3
            width = int(self.width() * fraction)
            rect = QRect(0 if side == 'left' else self.width() - width, 48, width, max(0, self.height() - 48))
            label = f'{self.drag_view} · {"equal" if equal else "compact"} {side}\nRelease to apply · Escape to cancel'
        self.preview.setGeometry(rect)
        self.preview.setText(label)
        self.preview.show()
        self.preview.raise_()

    def cancel_preview(self):
        self.escape.setEnabled(False)
        self.preview_target = None
        self.preview.hide()

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.drag_view = bytes(event.mimeData().data(MIME)).decode()
        if self.drag_view in self.widgets and (self.drag_view == 'Chat' or self.session_id is not None):
            self.show_preview(event.position().toPoint())
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.cancel_preview()

    def dropEvent(self, event):
        view = bytes(event.mimeData().data(MIME)).decode()
        target = self.preview_target
        self.cancel_preview()
        if target and view in VIEWS and self.arrange(view, *target):
            event.acceptProposedAction()
