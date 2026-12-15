"""BU116 - the detected question is sent, and the two answer modes."""
import json
import os
import tempfile
import unittest
from datetime import datetime

from src.assistant.live_qa import (
    CANDIDATE_CONTEXT_PREAMBLE, CANDIDATE_QUESTION_PREAMBLE, DetectedQuestion,
    EARLIER_TRANSCRIPT_PREAMBLE, QUESTION_PREAMBLE, answer_instruction,
    build_question_for_candidate, build_question_from_records,
    strip_transcript_evidence,
)
from src.app.pixel_widgets import PixelAnswerCard, format_answer_html
from src.app.window import AssistantQueryThread
from src.config import LIVE_QA
from src.assistant.answer_modes import build_instructions, builtin, builtin_modes

# The answer box's modes are the assistants (Transcripts/General were removed).
MODE_IDS = [m.id for m in builtin_modes()]
DEFAULT_MODE = MODE_IDS[0]
from tests.detached_harness import DetachedHarness, app

_app = app()

DETECTED_AT = datetime(2026, 9, 16, 10, 0, 30)


def candidate(text="Do we need the right edge too?", indices=(0,)):
    return DetectedQuestion(
        text=text, asker="system", kind="genuine", directed_at_user=True,
        answerable=True, confidence=0.95, record_indices=list(indices),
        detected_at=DETECTED_AT,
    )


class _Record:
    def __init__(self, text, source="system", offset=0):
        self.text = text
        self.source = source
        self.start_dt = datetime(2026, 9, 16, 10, 0, offset)
        self.end_dt = None


# =========================
# The auto-answer question
# =========================

class CandidateQuestionTest(unittest.TestCase):
    def setUp(self):
        self.records = [
            _Record("the integral runs over the left edge", offset=0),
            _Record("do we need the right edge too", offset=5),
        ]

    def test_the_detected_question_is_in_the_message(self):
        question = build_question_for_candidate(candidate(), self.records)
        self.assertIn("Do we need the right edge too?", question)

    def test_the_question_comes_before_its_context(self):
        question = build_question_for_candidate(candidate(), self.records)
        self.assertLess(question.index("Do we need the right edge too?"),
                        question.index(CANDIDATE_CONTEXT_PREAMBLE))

    def test_the_context_is_labelled_as_context(self):
        question = build_question_for_candidate(candidate(), self.records)
        self.assertIn(CANDIDATE_QUESTION_PREAMBLE, question)
        self.assertIn(CANDIDATE_CONTEXT_PREAMBLE, question)
        self.assertIn("[10:00:00] System: the integral runs over the left edge",
                      question)

    def test_it_does_not_use_the_manual_path_preamble(self):
        # That one says "answer the question in the following excerpt", which
        # is the work the detector already did.
        question = build_question_for_candidate(candidate(), self.records)
        self.assertNotIn(QUESTION_PREAMBLE, question)

    def test_unresolvable_indices_still_ask_the_question(self):
        question = build_question_for_candidate(candidate(), [])
        self.assertEqual(question, "Do we need the right edge too?")

    def test_empty_context_records_still_ask_the_question(self):
        question = build_question_for_candidate(candidate(), [_Record("  ")])
        self.assertEqual(question, "Do we need the right edge too?")

    def test_a_candidate_with_no_text_falls_back_to_the_excerpt(self):
        question = build_question_for_candidate(candidate(text="  "), self.records)
        self.assertTrue(question.startswith(QUESTION_PREAMBLE))

    def test_nothing_at_all_is_an_empty_question(self):
        self.assertEqual(build_question_for_candidate(candidate(text=""), []), "")

    def test_the_manual_builder_is_unchanged(self):
        question = build_question_from_records(self.records)
        self.assertTrue(question.startswith(QUESTION_PREAMBLE))
        self.assertIn("[10:00:05] System: do we need the right edge too",
                      question)


class TranscriptEvidenceTest(unittest.TestCase):
    """The transcript before a live question is sent as evidence.

    During a live session the search index does not exist yet, so this is the
    only way the answer - usually said before the question - reaches the model.
    """

    def setUp(self):
        self.history = [
            _Record("I have a ukulele", "mic", offset=0),
            _Record("what's the instrument that I own?", "mic", offset=30),
        ]

    def test_a_candidate_answer_sees_what_was_said_before(self):
        question = build_question_for_candidate(
            candidate("What's the instrument that I own?"), self.history)
        self.assertIn("I have a ukulele", question)

    def test_the_manual_path_sends_the_transcript_before_the_selection(self):
        question = build_question_from_records(self.history[1:], self.history[:1])
        self.assertIn(EARLIER_TRANSCRIPT_PREAMBLE, question)
        self.assertLess(question.index("the instrument that I own"),
                        question.index("I have a ukulele"))

    def test_the_evidence_keeps_the_newest_lines_within_budget(self):
        records = [_Record(f"line {i:02d} " + "x" * 80, offset=i) for i in range(40)]
        old = LIVE_QA.get("answer_context_chars")
        LIVE_QA["answer_context_chars"] = 500
        try:
            question = build_question_for_candidate(candidate(), records)
        finally:
            LIVE_QA["answer_context_chars"] = old
        evidence = question.split(CANDIDATE_CONTEXT_PREAMBLE, 1)[1]
        self.assertIn("line 39", evidence)
        self.assertNotIn("line 00", evidence)
        self.assertLessEqual(len(evidence.strip()), 500)

    def test_the_reference_match_sees_only_the_question(self):
        question = build_question_for_candidate(candidate(), self.history)
        stripped = strip_transcript_evidence(question)
        self.assertIn("Do we need the right edge too?", stripped)
        self.assertNotIn("ukulele", stripped)


# =========================
# Answer mode -> instruction
# =========================

class AnswerInstructionTest(unittest.TestCase):

    def test_the_two_modes_differ(self):
        self.assertNotEqual(answer_instruction("transcripts"),
                            answer_instruction("general"))

    def test_transcripts_asks_for_the_labelled_lines(self):
        text = answer_instruction("transcripts")
        self.assertIn("From transcripts:", text)
        self.assertIn("General knowledge:", text)

    def test_general_asks_for_no_prefix(self):
        self.assertIn("No label or prefix", answer_instruction("general"))


    def test_an_unknown_mode_falls_back_to_transcripts(self):
        self.assertEqual(answer_instruction("nonsense"),
                         answer_instruction("transcripts"))


# =========================
# The window
# =========================

class _Harness(DetachedHarness):
    """Records what would have been asked instead of asking it."""

    def __init__(self, prefs_path=None):
        super().__init__(prefs_path=prefs_path)
        self.assistant_service = object()
        self.answers_started = []

    def _start_detached_answer(self, card_id, question):
        self.answers_started.append((card_id, question))


# =========================
# Instruction routing
# =========================

class _FakeService:
    """Just enough of AssistantAnswerService to see which agent was asked."""

    def __init__(self):
        self._agents = {
            "research_helper": {
                "label": "Research Helper",
                "model": "google/gemini-3.8-flash",
                "system_instruction": "chat pane instruction",
            },
        }

    async def ask_async(self, **kwargs):  # pragma: no cover - not run here
        raise AssertionError("not called in these tests")


class InstructionRoutingTest(unittest.TestCase):
    def setUp(self):
        self.service = _FakeService()

    def _thread(self, system_instruction=None):
        return AssistantQueryThread(
            assistant_service=self.service,
            question="q",
            agent_id="research_helper",
            explicit_scope="current_session",
            active_session_id=1,
            selected_session_id=1,
            conversation_id=None,
            system_instruction=system_instruction,
        )

    def test_the_chat_ask_flow_is_unchanged(self):
        thread = self._thread()
        self.assertEqual(thread._effective_agent_id(), "research_helper")
        self.assertEqual(set(self.service._agents), {"research_helper"})

    def test_a_live_answer_asks_under_a_derived_agent(self):
        thread = self._thread(answer_instruction("transcripts"))
        agent_id = thread._effective_agent_id()
        self.assertNotEqual(agent_id, "research_helper")
        self.assertEqual(
            self.service._agents[agent_id]["system_instruction"],
            answer_instruction("transcripts"),
        )

    def test_the_derived_agent_keeps_the_chat_agents_model(self):
        thread = self._thread(answer_instruction("general"))
        agent_id = thread._effective_agent_id()
        self.assertEqual(self.service._agents[agent_id]["model"],
                         self.service._agents["research_helper"]["model"])

    def test_the_chat_agents_own_instruction_is_not_overwritten(self):
        self._thread(answer_instruction("general"))._effective_agent_id()
        self.assertEqual(
            self.service._agents["research_helper"]["system_instruction"],
            "chat pane instruction",
        )

    def test_the_two_modes_get_two_agents(self):
        first = self._thread(answer_instruction("transcripts"))._effective_agent_id()
        second = self._thread(answer_instruction("general"))._effective_agent_id()
        self.assertNotEqual(first, second)

    def test_the_same_instruction_reuses_one_agent(self):
        first = self._thread(answer_instruction("general"))._effective_agent_id()
        second = self._thread(answer_instruction("general"))._effective_agent_id()
        self.assertEqual(first, second)
        self.assertEqual(len(self.service._agents), 2)


class _Signal:
    """A Signal-shaped stand-in for the capturing thread above."""

    def connect(self, *_args, **_kwargs):
        pass

    def disconnect(self, *_args, **_kwargs):
        pass


# =========================
# Rendering
# =========================

class AnswerLabelRenderingTest(unittest.TestCase):
    def test_the_transcripts_label_survives_as_its_own_line(self):
        html = format_answer_html("From transcripts: the left edge only.")
        self.assertIn("From transcripts:", html)
        self.assertIn("<b>", html)

    def test_both_labels_are_rendered_on_separate_lines(self):
        html = format_answer_html(
            "From transcripts: No answer found\n"
            "General knowledge: Gauss's theorem relates them."
        )
        self.assertIn("<br>", html)
        self.assertIn("From transcripts:", html)
        self.assertIn("General knowledge:", html)

    def test_a_documents_label_is_recognised(self):
        html = format_answer_html("From documents: exercise 4 is on page 7.")
        self.assertIn("From documents:", html)
        self.assertIn("<b>", html)

    def test_an_unlabelled_answer_renders_as_before(self):
        html = format_answer_html("Gauss's theorem relates them.")
        self.assertEqual(html, "Gauss&#x27;s theorem relates them.")

    def test_a_sentence_merely_starting_with_from_is_not_a_label(self):
        html = format_answer_html("From the slides the answer is: page 7.")
        self.assertNotIn("<b>", html)

    def test_markdown_inside_a_labelled_line_still_renders(self):
        html = format_answer_html("From transcripts: the **left** edge.")
        self.assertIn("<b>left</b>", html)

    def test_empty_text_renders_to_nothing(self):
        self.assertEqual(format_answer_html(""), "")

    def test_the_card_accepts_the_rendered_html(self):
        card = PixelAnswerCard("q", "10:00:00")
        card.set_answer(format_answer_html("From transcripts: yes."))
        self.assertIn("From transcripts:", card.body_label.text())


if __name__ == "__main__":
    unittest.main()
