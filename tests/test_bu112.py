"""BU112 - detached window two-column layout and transcript polish.

Qt runs offscreen so the column builders and the stream exercise the real
widgets. See tests/detached_harness.py for how a MainWindow is stood up
without its database and session manager.
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QComboBox, QLabel

from src.app.pixel_widgets import PixelBubble, PixelSectionTitle, PixelToolButton
from tests.detached_harness import T0, DetachedHarness, app

_app = app()


class PreferenceRoundTripTest(unittest.TestCase):
    """_read_preferences / _update_preferences keep unrelated keys intact."""

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.unlink(self.path)
        self.h = DetachedHarness(prefs_path=self.path)

    def tearDown(self):
        if os.path.exists(self.path):
            os.unlink(self.path)

    def test_missing_file_reads_as_empty(self):
        self.assertEqual(self.h._read_preferences(), {})

    def test_unreadable_file_reads_as_empty(self):
        with open(self.path, "w") as fh:
            fh.write("{not json")
        self.assertEqual(self.h._read_preferences(), {})

    def test_layout_round_trips_without_clobbering_other_keys(self):
        with open(self.path, "w") as fh:
            json.dump({"enable_live_transcription": False}, fh)

        self.h._update_preferences({
            "detached_splitter_sizes": [400, 640],
            "detached_window_geometry": [10, 20, 1040, 620],
        })

        prefs = self.h._read_preferences()
        self.assertEqual(prefs["detached_splitter_sizes"], [400, 640])
        self.assertEqual(prefs["detached_window_geometry"], [10, 20, 1040, 620])
        self.assertIs(prefs["enable_live_transcription"], False)


if __name__ == "__main__":
    unittest.main()


