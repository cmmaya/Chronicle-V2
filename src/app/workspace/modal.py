"""Modal editors displayed over their owning desktop view."""

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QMessageBox, QToolTip, QVBoxLayout, QWidget
from shiboken6 import isValid

from .. import theme


class WorkspaceModal(QDialog):
    def __init__(self, parent, size, resizable=False):
        owner = QWidget.window(parent) if parent is not None else None
        super().__init__(owner, (Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint |
                                 Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
                         if resizable else Qt.Dialog | Qt.FramelessWindowHint)
        self._resizable = resizable
        self._preferred_size = size
        self._dismiss_prompt = None
        self._return_focus = QApplication.focusWidget()
        self.setWindowModality(Qt.WindowModal)
        self.setAttribute(Qt.WA_TranslucentBackground, not resizable)
        self.surface = QFrame(self)
        self.surface.setObjectName("WorkspaceModalSurface")
        self.surface.setStyleSheet(
            f"#WorkspaceModalSurface {{ background: {theme.semantic('surface')}; "
            f"border: 1px solid {theme.semantic('border')}; border-radius: 12px; }}")
        self.overlay_layout = QVBoxLayout(self)
        self.overlay_layout.setContentsMargins(16, 16, 16, 16)
        self.overlay_layout.addWidget(self.surface, 1 if resizable else 0,
                                      Qt.Alignment() if resizable else Qt.AlignCenter)
        if resizable:
            self.overlay_layout.setContentsMargins(0, 0, 0, 0)
            self.setSizeGripEnabled(True)

    def _fit_owner(self):
        owner = self.parentWidget()
        if self._resizable:
            screen = owner.screen() if owner is not None else QApplication.primaryScreen()
            available = screen.availableGeometry()
            width = min(self._preferred_size[0], max(1, available.width() - 48))
            height = min(self._preferred_size[1], max(1, available.height() - 80))
            self.resize(width, height)
            self.move(available.center() - self.rect().center())
            return
        if owner is not None and owner.isVisible():
            self.setGeometry(QRect(owner.mapToGlobal(QPoint()), owner.size()))
        else:
            self.resize(self._preferred_size[0] + 32, self._preferred_size[1] + 32)
        width, height = self._preferred_size
        self.surface.setFixedSize(max(1, min(width, self.width() - 32)),
                                  max(1, min(height, self.height() - 32)))

    def showEvent(self, event):
        self._fit_owner()
        if self.parentWidget() is not None:
            self.parentWidget().installEventFilter(self)
        super().showEvent(event)

    def eventFilter(self, obj, event):
        if not self._resizable and obj is self.parentWidget() and event.type() in (QEvent.Move, QEvent.Resize):
            self._fit_owner()
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        if self._resizable:
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 115))
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.surface.geometry().contains(event.position().toPoint()):
            event.accept()
            self.reject()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        control = self.focusWidget()
        if event.key() == Qt.Key_F1 and control is not None and control.toolTip():
            QToolTip.showText(control.mapToGlobal(control.rect().bottomLeft()), control.toolTip(), control)
            event.accept()
            return
        super().keyPressEvent(event)

    def has_unsaved_changes(self):
        raise NotImplementedError

    def save(self):
        raise NotImplementedError

    def reject(self):
        if self._dismiss_prompt is not None:
            self._dismiss_prompt.raise_()
            return
        if not self.has_unsaved_changes():
            super().reject()
            return
        prompt = QMessageBox(QMessageBox.NoIcon, "Unsaved changes",
                             "Save your changes before closing?", parent=self)
        prompt.setWindowFlag(Qt.FramelessWindowHint)
        prompt.setObjectName("WorkspaceDismissPrompt")
        prompt.setStyleSheet(
            f"#WorkspaceDismissPrompt {{ background: {theme.semantic('surface')}; "
            f"border: 1px solid {theme.semantic('border')}; }} "
            "QPushButton { padding: 5px 12px; }")
        save = prompt.addButton("Save", QMessageBox.AcceptRole)
        discard = prompt.addButton("Discard", QMessageBox.DestructiveRole)
        keep = prompt.addButton("Keep editing", QMessageBox.RejectRole)
        prompt.setDefaultButton(keep)
        prompt.setEscapeButton(keep)
        self._dismiss_prompt = prompt

        def choose(_result):
            self._dismiss_prompt = None
            choice = prompt.clickedButton()
            prompt.deleteLater()
            if choice == save:
                self.save()
            elif choice == discard:
                self.done(QDialog.Rejected)

        prompt.finished.connect(choose)
        prompt.open()

    def done(self, result):
        owner = self.parentWidget()
        if owner is not None:
            owner.removeEventFilter(self)
        super().done(result)
        if owner is not None and isValid(owner) and owner.isVisible():
            owner.activateWindow()
        control = self._return_focus
        if control is not None and isValid(control) and control.isVisible():
            control.setFocus(Qt.OtherFocusReason)
