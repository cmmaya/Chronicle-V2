"""BU115 - auto mode controls and detected-question cards."""
import json
import os
import tempfile
import unittest
from datetime import datetime

from PySide6.QtWidgets import QToolButton

from src.assistant.live_qa import DetectedQuestion, passes_mode_policy
from src.app.pixel_widgets import PixelAnswerCard, PixelCandidateCard
from src.config import LIVE_QA
from tests.detached_harness import DetachedHarness, app

_app = app()

DETECTED_AT = datetime(2026, 9, 16, 10, 0, 30)


def candidate(kind="genuine", answerable=True, directed=True, confidence=0.95,
              text="Do we need the right edge too?", indices=(1,)):
    return DetectedQuestion(
        text=text, asker="system", kind=kind, directed_at_user=directed,
        answerable=answerable, confidence=confidence,
        record_indices=list(indices), detected_at=DETECTED_AT,
    )


class ModePolicyTest(unittest.TestCase):
    def test_a_genuine_answerable_question_is_surfaced(self):
        self.assertTrue(passes_mode_policy(candidate()))

    def test_a_request_is_surfaced(self):
        self.assertTrue(passes_mode_policy(candidate(kind="request")))

    def test_rhetorical_is_never_surfaced(self):
        self.assertFalse(passes_mode_policy(candidate(kind="rhetorical")))

    def test_discourse_is_never_surfaced(self):
        self.assertFalse(passes_mode_policy(candidate(kind="discourse")))

    def test_a_hidden_candidate_says_why(self):
        from src.assistant.live_qa import mode_policy_reason
        self.assertIsNone(mode_policy_reason(candidate()))
        self.assertEqual(mode_policy_reason(candidate(kind="rhetorical")),
                         "judged rhetorical")
        self.assertEqual(mode_policy_reason(candidate(answerable=False)),
                         "judged not answerable")
        self.assertIn("aimed at you",
                      mode_policy_reason(candidate(directed=False), True))

    def test_an_unanswerable_question_is_not_surfaced(self):
        self.assertFalse(passes_mode_policy(candidate(answerable=False)))

    def test_rhetorical_stays_hidden_even_when_aimed_at_the_user(self):
        self.assertFalse(passes_mode_policy(candidate(kind="rhetorical",
                                                      directed=True)))

    def test_directed_filter_off_surfaces_a_question_aimed_elsewhere(self):
        self.assertTrue(passes_mode_policy(candidate(directed=False),
                                           directed_at_user_only=False))

    def test_directed_filter_on_hides_a_question_aimed_elsewhere(self):
        self.assertFalse(passes_mode_policy(candidate(directed=False),
                                            directed_at_user_only=True))

    def test_directed_filter_on_still_surfaces_one_aimed_at_the_user(self):
        self.assertTrue(passes_mode_policy(candidate(directed=True),
                                           directed_at_user_only=True))

    def test_none_is_not_surfaced(self):
        self.assertFalse(passes_mode_policy(None))


if __name__ == "__main__":
    unittest.main()
