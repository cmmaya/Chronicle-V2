"""BU111 - structured transcript records and detached bubble grouping.

Runs Qt offscreen so the detached-stream tests exercise the real widgets.
See tests/detached_harness.py for how a MainWindow is stood up without its
database and session manager.
"""
import os
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.app.window import (
    TRANSCRIPT_MAX_GROUP_SECONDS,
    TRANSCRIPT_PAUSE_GAP_SECONDS,
    should_extend_group,
)
from tests.detached_harness import T0, DetachedHarness, app

_app = app()


def _harness():
    return DetachedHarness()


def _group(start_dt, last_end):
    return {"row": None, "bubble": None, "start_dt": start_dt, "last_end": last_end}


class ShouldExtendGroupTest(unittest.TestCase):
    def test_no_group_never_extends(self):
        self.assertFalse(should_extend_group(None, T0, T0 + timedelta(seconds=5)))

    def test_gap_under_threshold_extends(self):
        group = _group(T0, T0 + timedelta(seconds=5))
        start = T0 + timedelta(seconds=5 + TRANSCRIPT_PAUSE_GAP_SECONDS - 0.5)
        self.assertTrue(should_extend_group(group, start, start + timedelta(seconds=5)))

    def test_gap_exactly_at_threshold_extends(self):
        group = _group(T0, T0 + timedelta(seconds=5))
        start = T0 + timedelta(seconds=5 + TRANSCRIPT_PAUSE_GAP_SECONDS)
        self.assertTrue(should_extend_group(group, start, start + timedelta(seconds=1)))

    def test_gap_over_threshold_breaks(self):
        group = _group(T0, T0 + timedelta(seconds=5))
        start = T0 + timedelta(seconds=5 + TRANSCRIPT_PAUSE_GAP_SECONDS + 0.1)
        self.assertFalse(should_extend_group(group, start, start + timedelta(seconds=1)))

    def test_duration_exactly_at_cap_extends(self):
        group = _group(T0, T0 + timedelta(seconds=TRANSCRIPT_MAX_GROUP_SECONDS - 5))
        start = T0 + timedelta(seconds=TRANSCRIPT_MAX_GROUP_SECONDS - 5)
        end = T0 + timedelta(seconds=TRANSCRIPT_MAX_GROUP_SECONDS)
        self.assertTrue(should_extend_group(group, start, end))

    def test_duration_over_cap_breaks(self):
        group = _group(T0, T0 + timedelta(seconds=TRANSCRIPT_MAX_GROUP_SECONDS - 5))
        start = T0 + timedelta(seconds=TRANSCRIPT_MAX_GROUP_SECONDS - 5)
        end = T0 + timedelta(seconds=TRANSCRIPT_MAX_GROUP_SECONDS + 0.1)
        self.assertFalse(should_extend_group(group, start, end))

    def test_missing_datetimes_break(self):
        group = _group(T0, T0 + timedelta(seconds=5))
        self.assertFalse(should_extend_group(group, None, T0 + timedelta(seconds=10)))
        self.assertFalse(should_extend_group(group, T0 + timedelta(seconds=6), None))

    def test_group_without_timing_breaks(self):
        self.assertFalse(
            should_extend_group(_group(None, None), T0, T0 + timedelta(seconds=5))
        )


class HistoryShimTest(unittest.TestCase):

    def test_history_is_empty_without_records(self):
        self.assertEqual(_harness()._transcription_history, [])


if __name__ == "__main__":
    unittest.main()
