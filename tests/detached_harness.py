"""Shared test harness: a MainWindow without its application.

``MainWindow.__init__`` builds the whole application - menus, panels, a session
manager and a database connection - so the tests cannot construct one.
``DetachedHarness`` *subclasses* ``MainWindow`` and skips only its
``__init__``, seeding by hand the handful of attributes the code under test
reads. Every method under test is the real one, reached through the real class.

The name is historical: it was written for the detached transcripts window
(BU111-BU117), which BU237 removed. The companion replaced it.
"""
import os
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow

from src.app.window import MainWindow

T0 = datetime(2026, 9, 16, 10, 0, 0)


def app() -> QApplication:
    return QApplication.instance() or QApplication([])


class DetachedHarness(MainWindow):
    """A MainWindow whose methods are live and whose app is not."""

    def __init__(self, prefs_path=None):
        QMainWindow.__init__(self)  # deliberately not MainWindow.__init__

        self.session_manager = None
        self.assistant_service = None
        self._selected_session_id = None
        self._prefs_path = prefs_path

        self._transcript_records = []
        self._transcript_groups = {}
        self._displaying_inserted_transcript = False

        self.status_messages = []

    # --- stubs for the application surface the code touches ---------------

    def _make_icon(self, filename: str) -> QIcon:
        return QIcon()

    def _on_status_update(self, message: str, is_error: bool = False):
        self.status_messages.append((message, is_error))

    def _get_preferences_path(self):
        return self._prefs_path

    def _current_display_session_id(self):
        return self._selected_session_id
