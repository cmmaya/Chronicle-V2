"""Two retained reading panes with native tab dragging and keyboard layout actions."""
from PySide6.QtCore import Qt, QMimeData, QPoint, QRect
from PySide6.QtGui import QDrag, QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTabBar,
                              QSplitter, QToolButton, QMenu, QLabel, QApplication)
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
            self.setStyleSheet(f"""
                QTabBar::tab {{ background: {theme.semantic('navigation')}; color: {theme.semantic('secondary')}; padding: 8px 12px; border: none; border-bottom: 2px solid transparent; }}
                QTabBar::tab:selected {{ background: {theme.semantic('canvas')}; color: {theme.semantic('text')}; font-weight: 600; border-bottom: 3px solid {theme.semantic('focus')}; }}
                QTabBar::tab:hover {{ background: {theme.semantic('hover')}; }}
                QTabBar::tab:disabled {{ color: {theme.semantic('disabled_text')}; }}
                QTabBar:focus {{ border: 2px solid {theme.semantic('focus')}; }}
            """)
        self.setAccessibleName(f'Pane {pane + 1} views')
        self.setToolTip('Drag a tab to split or merge. Layout menu provides keyboard equivalents.')
        for view in VIEWS:
            self.addTab(view)
        self.currentChanged.connect(lambda i: dock.select(pane, VIEWS[i]))

    def mousePressEvent(self, event):
        self.before_drag = self.dock.state()
        self.origin = event.position().toPoint() if event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self.origin is not None and event.buttons() & Qt.LeftButton
                and (event.position().toPoint() - self.origin).manhattanLength()
                >= QApplication.startDragDistance()):
            index = self.tabAt(self.origin)
            self.origin = None
            if index < 0 or not self.isTabEnabled(index):
                return
            if self.before_drag is not None:
                self.dock.restore(self.before_drag)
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
        self.panes, self.tabs, self.bodies = [], [], []
        self.parking = QWidget(self)
        self.parking.hide()
        for index in range(2):
            pane = QWidget()
            pane.setMinimumWidth(300)
            layout = QVBoxLayout(pane)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            bar = QHBoxLayout()
            tabs = ViewTabs(self, index)
            bar.addWidget(tabs, 1)
            menu_button = QToolButton()
            menu_button.setText('Layout ▾')
            menu_button.setAccessibleName(f'Pane {index + 1} layout')
            menu_button.setPopupMode(QToolButton.InstantPopup)
            menu = QMenu(menu_button)
            menu.aboutToShow.connect(lambda i=index, m=menu: self.populate_menu(m, i))
            menu_button.setMenu(menu)
            bar.addWidget(menu_button)
            layout.addLayout(bar)
            body = QVBoxLayout()
            body.setContentsMargins(0, 0, 0, 0)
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

    def add_notes(self, notes):
        self.widgets['Notes'] = notes
        notes.setParent(self.parking)
        self.refresh_tabs()

    def refresh_tabs(self):
        for pane, tabs in enumerate(self.tabs):
            tabs.blockSignals(True)
            for i, view in enumerate(VIEWS):
                tabs.setTabEnabled(i, view == 'Chat' or self.session_id is not None)
                tabs.setTabToolTip(i, 'Choose a session in Scope first.' if view != 'Chat' and self.session_id is None else f'Open {view}; drag to arrange panes')
            if pane < len(self.views):
                tabs.setCurrentIndex(VIEWS.index(self.views[pane]))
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
        self.session_id = session_id
        if session_id is None:
            if self.views != ['Chat']:
                self.suspended = (list(self.views), self.splitter.sizes())
            self.apply(['Chat'])
        elif self.suspended:
            views, sizes = self.suspended
            self.suspended = None
            self.apply(views, sizes)
        self.refresh_tabs()

    def apply(self, views, sizes=None):
        if not views or len(views) > 2 or len(set(views)) != len(views):
            return False
        if any(v not in self.widgets or (v != 'Chat' and self.session_id is None) for v in views):
            return False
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
        views = list(self.views)
        if view in views:
            other = views.index(view)
            views[other], views[pane] = views[pane], views[other]
        else:
            views[pane] = view
        self.apply(views)

    def arrange(self, view, side='full', equal=True):
        if view != 'Chat' and self.session_id is None:
            return False
        if side == 'full':
            return self.apply([view])
        other = next((v for v in self.views if v != view), 'Chat')
        if other == view:
            other = 'Transcript'
        views = [view, other] if side == 'left' else [other, view]
        sizes = [1, 1]
        if not equal and 'Chat' in views:
            sizes = [7 if v == 'Chat' else 3 for v in views]
        return self.apply(views, [s * 1000 for s in sizes])

    def populate_menu(self, menu, pane):
        menu.clear()
        view = self.views[pane]
        for label, side, equal in [('Full width (merge)', 'full', True),
                                   ('Split left · equal', 'left', True),
                                   ('Split right · equal', 'right', True),
                                   ('Split left · compact beside Chat', 'left', False),
                                   ('Split right · compact beside Chat', 'right', False)]:
            action = menu.addAction(label)
            action.setEnabled(self.session_id is not None or side == 'full')
            action.triggered.connect(lambda checked=False, v=view, s=side, e=equal: self.arrange(v, s, e))

    def target_at(self, point):
        if point.y() < 48:
            return ('full', True)
        fraction = point.x() / max(1, self.width())
        return ('left' if fraction < .5 else 'right', .18 <= fraction <= .82)

    def show_preview(self, point):
        self.escape.setEnabled(True)
        self.preview_target = self.target_at(point)
        side, equal = self.preview_target
        if side == 'full':
            rect = self.rect()
            label = f'{self.drag_view} · full width'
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
        if self.drag_view in VIEWS and (self.drag_view == 'Chat' or self.session_id is not None):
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
