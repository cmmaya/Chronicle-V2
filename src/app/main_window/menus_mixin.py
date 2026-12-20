"""MainWindow app menu, logs and window actions methods, moved verbatim from src/app/window.py (BU273)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import QPushButton, QApplication
from PySide6.QtCore import Qt
from .. import theme

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QDialog = WindowName("QDialog")


class MenusMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    @staticmethod
    def _present_window(window: QDialog):
        """Show a summary / screenshot window in front of everything else.

        These windows are non-modal, so several can stay open side by side
        and none blocks another. The exception is when a modal dialog (All
        Sessions) is up: a non-modal window would open behind it and ignore
        input, so it becomes modal too and stacks on top until closed.
        """
        if not window.isVisible() and QApplication.activeModalWidget() is not None:
            window.setWindowModality(Qt.ApplicationModal)
        if window.isMinimized():
            window.showNormal()
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_show_app_logs_toggled(self, checked):
        """Show or hide the app log line and remember the choice."""
        self._apply_app_logs_visibility(checked)
        self._update_preferences({'show_app_logs': bool(checked)})

    def _apply_app_logs_visibility(self, visible: bool):
        if hasattr(self, 'app_logs_container'):
            self.app_logs_container.setVisible(visible)

    def _add_app_log(self, message: str, is_error: bool = False):
        """Add a log message to the app logs widget (shows only the last message).

        Args:
            message: The log message to display
            is_error: Whether this is an error message (not used - same style for all)
        """
        if not hasattr(self, 'app_logs_layout'):
            return

        # Remove previous log message (only keep one)
        while self._app_logs_messages:
            old_log = self._app_logs_messages.pop()
            old_log.deleteLater()

        # Create log message as clickable label
        log_label = QPushButton(message)
        log_label.setObjectName("AppLogMessage")
        log_label.setCursor(Qt.PointingHandCursor)
        log_label.setFlat(True)

        # Mismo estilo: Courier New 10pt bold
        log_label.setStyleSheet(f"""
            QPushButton#AppLogMessage {{
                color: {_C.AMBER_150_C};
                background: transparent;
                border: none;
                text-align: left;
                padding: 0px 4px;
                font-family: 'Courier New';
                font-size: 10pt;
                font-weight: bold;
            }}
            QPushButton#AppLogMessage:hover {{
                background: transparent;
            }}
            QPushButton#AppLogMessage:pressed {{
                background: transparent;
            }}
        """)
        if not theme.is_pixel():
            log_label.setStyleSheet(theme.NATIVE_QSS + f"""
                QPushButton#AppLogMessage {{
                    color: {_C.GREY_450}; background: transparent; border: none;
                    text-align: left; padding: 0px 4px; font-size: 12px; font-weight: 400;
                }}
                QPushButton#AppLogMessage:hover {{ color: {_C.GREY_300}; }}
            """)

        # Make it clickable to hide
        log_label.clicked.connect(lambda: self._hide_app_log(log_label))

        # Insert before the stretch
        self.app_logs_layout.insertWidget(self.app_logs_layout.count() - 1, log_label)

        # Store reference
        self._app_logs_messages.append(log_label)

    def _hide_app_log(self, log_label):
        """Hide a log message when clicked."""
        log_label.hide()
        if log_label in self._app_logs_messages:
            self._app_logs_messages.remove(log_label)

    def _show_startup_window(self):
        # Each launch begins with one main window, regardless of the last session.
        self.dock_workspace.apply(['Chat'])
        self.dock_workspace.suspended = None
        self._raise_main_window()

    def _quit_chronicle(self):
        self._quit_requested = True
        self.close()

    def _raise_main_window(self):
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _restart_app(self):
        """Close Chronicle and start it again (BU129).

        Goes through the normal close, so an active session still asks before
        stopping; if the user keeps it, nothing restarts.
        """
        self.restart_requested = True
        if not self.close():
            self.restart_requested = False
            return
        QApplication.quit()
