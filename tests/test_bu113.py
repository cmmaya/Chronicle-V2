"""BU113 - manual chunk selection and answer from the context menu.

Splits into three parts: the Qt-free question assembly in
``src/assistant/live_qa.py``, the pure selection math in
``resolve_chunk_selection``, and the widget-level wiring driven through the
shared harness (see tests/detached_harness.py).
"""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt

from src.assistant.live_qa import (
    MAX_OVERLAP_WORDS,
    QUESTION_PREAMBLE,
    build_question_from_records,
    collapse_overlap,
    timestamp_range,
)
from src.app.pixel_widgets import PixelAnswerCard
from src.app.window import resolve_chunk_selection
from tests.detached_harness import T0, DetachedHarness, app

_app = app()


def rec(text, source="mic", offset=0, duration=5):
    start = T0 + timedelta(seconds=offset)
    return SimpleNamespace(
        text=text,
        source=source,
        start_dt=start,
        end_dt=start + timedelta(seconds=duration),
        transcript_id=None,
        display_text=f"[{start.strftime('%H:%M:%S')}] {source}: {text}",
    )


class CollapseOverlapTest(unittest.TestCase):
    def test_no_overlap_is_left_alone(self):
        self.assertEqual(collapse_overlap("alpha beta", "gamma delta"),
                         "gamma delta")

    def test_trailing_words_are_dropped_from_the_next_chunk(self):
        self.assertEqual(
            collapse_overlap("we need the boundary condition",
                             "boundary condition at the left edge"),
            "at the left edge",
        )

    def test_longest_overlap_wins(self):
        self.assertEqual(
            collapse_overlap("the value at the", "the value at the left edge"),
            "left edge",
        )

    def test_matching_ignores_case_and_trailing_punctuation(self):
        self.assertEqual(
            collapse_overlap("at the left edge.", "Left edge, we said"),
            "we said",
        )

    def test_surviving_text_keeps_its_original_casing(self):
        self.assertEqual(collapse_overlap("hello there", "There Was A Plan"),
                         "Was A Plan")

    def test_fully_contained_chunk_collapses_to_nothing(self):
        self.assertEqual(collapse_overlap("alpha beta gamma", "beta gamma"), "")

    def test_empty_inputs_pass_through(self):
        self.assertEqual(collapse_overlap("", "something"), "something")
        self.assertEqual(collapse_overlap("something", ""), "")

    def test_a_long_repeat_is_not_treated_as_overlap(self):
        words = " ".join(f"w{i}" for i in range(MAX_OVERLAP_WORDS + 4))
        # Beyond the cap the speaker really is repeating themselves, so the
        # text is kept rather than silently deleted.
        self.assertNotEqual(collapse_overlap(words, words), "")


class BuildQuestionTest(unittest.TestCase):
    def test_empty_selection_produces_no_question(self):
        self.assertEqual(build_question_from_records([]), "")
        self.assertEqual(build_question_from_records(None), "")

    def test_single_record_carries_source_and_time(self):
        question = build_question_from_records([rec("what is x?", "mic", 0)])
        self.assertIn(QUESTION_PREAMBLE, question)
        self.assertIn("[10:00:00] Mic: what is x?", question)

    def test_system_source_is_labelled_system(self):
        question = build_question_from_records([rec("hello", "system", 0)])
        self.assertIn("System: hello", question)

    def test_records_are_ordered_by_time_not_by_argument_order(self):
        records = [rec("second", "mic", 30), rec("first", "mic", 0)]
        lines = build_question_from_records(records).splitlines()
        self.assertLess(lines.index("[10:00:00] Mic: first"),
                        lines.index("[10:00:30] Mic: second"))

    def test_overlap_between_consecutive_chunks_is_collapsed(self):
        records = [
            rec("we need the boundary condition", "mic", 0),
            rec("boundary condition at the left edge", "mic", 5),
        ]
        question = build_question_from_records(records)
        self.assertIn("[10:00:05] Mic: at the left edge", question)
        self.assertEqual(question.count("boundary condition"), 1)

    def test_overlap_is_only_collapsed_within_one_source(self):
        # Both streams saying the same words is two people agreeing, not the
        # recorder repeating itself.
        records = [
            rec("the left edge", "mic", 0),
            rec("the left edge", "system", 5),
        ]
        question = build_question_from_records(records)
        self.assertIn("Mic: the left edge", question)
        self.assertIn("System: the left edge", question)

    def test_blank_chunks_are_skipped(self):
        records = [rec("   ", "mic", 0), rec("real text", "mic", 5)]
        question = build_question_from_records(records)
        self.assertEqual(len(question.splitlines()[2:]), 1)

    def test_records_without_a_timestamp_still_render(self):
        r = rec("untimed", "mic", 0)
        r.start_dt = None
        self.assertIn("[--:--:--] Mic: untimed", build_question_from_records([r]))


class TimestampRangeTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(timestamp_range([]), "")

    def test_single_record_shows_one_time(self):
        self.assertEqual(timestamp_range([rec("a", "mic", 0, duration=0)]),
                         "10:00:00")

    def test_several_records_show_start_and_end(self):
        records = [rec("a", "mic", 0), rec("b", "mic", 30)]
        self.assertEqual(timestamp_range(records), "10:00:00 - 10:00:35")


class ChunkSelectionMathTest(unittest.TestCase):
    """The gesture model, over record indices rather than bubble rows.

    A grouped bubble holds several chunks, so the unit here is the chunk: these
    indices are positions in the record list, not rows on screen.
    """

    ORDER = [0, 1, 2, 3, 4]
    NONE = Qt.NoModifier
    CTRL = Qt.ControlModifier
    SHIFT = Qt.ShiftModifier

    def test_plain_click_replaces_the_selection(self):
        sel, anchor = resolve_chunk_selection(self.ORDER, [0, 1], 0, 3, self.NONE)
        self.assertEqual(sel, [3])
        self.assertEqual(anchor, 3)

    def test_ctrl_click_adds_and_keeps_display_order(self):
        sel, anchor = resolve_chunk_selection(self.ORDER, [3], 3, 1, self.CTRL)
        self.assertEqual(sel, [1, 3])
        self.assertEqual(anchor, 1)

    def test_ctrl_click_toggles_an_already_selected_chunk_off(self):
        sel, _ = resolve_chunk_selection(self.ORDER, [1, 3], 1, 3, self.CTRL)
        self.assertEqual(sel, [1])

    def test_a_drag_selects_the_run_it_touches(self):
        sel, anchor = resolve_chunk_selection(self.ORDER, [1], 1, 3, self.NONE,
                                              extending=True)
        self.assertEqual(sel, [1, 2, 3])
        self.assertEqual(anchor, 1)

    def test_a_drag_backwards_selects_the_same_run(self):
        sel, _ = resolve_chunk_selection(self.ORDER, [3], 3, 1, self.NONE,
                                         extending=True)
        self.assertEqual(sel, [1, 2, 3])

    def test_a_drag_shrinks_again_when_it_comes_back(self):
        # The run is recomputed from the anchor each move, so reversing a drag
        # gives the chunks back instead of leaving them stuck selected.
        sel, _ = resolve_chunk_selection(self.ORDER, [1], 1, 4, self.NONE,
                                         extending=True)
        self.assertEqual(sel, [1, 2, 3, 4])
        sel, _ = resolve_chunk_selection(self.ORDER, [1], 1, 2, self.NONE,
                                         extending=True)
        self.assertEqual(sel, [1, 2])

    def test_ctrl_drag_adds_its_run_to_what_was_held(self):
        sel, _ = resolve_chunk_selection(self.ORDER, [0], 3, 4, self.CTRL,
                                         extending=True)
        self.assertEqual(sel, [0, 3, 4])

    def test_shift_click_selects_the_same_run_a_drag_would(self):
        sel, anchor = resolve_chunk_selection(self.ORDER, [1], 1, 3, self.SHIFT)
        self.assertEqual(sel, [1, 2, 3])
        self.assertEqual(anchor, 1)

    def test_a_drag_without_an_anchor_behaves_like_a_plain_click(self):
        sel, anchor = resolve_chunk_selection(self.ORDER, [], None, 2, self.NONE,
                                              extending=True)
        self.assertEqual(sel, [2])
        self.assertEqual(anchor, 2)

    def test_hidden_chunks_drop_out_of_the_selection(self):
        visible = [0, 2, 4]  # 1 and 3 filtered away
        sel, _ = resolve_chunk_selection(visible, [0, 1, 2], 0, 4, self.CTRL)
        self.assertEqual(sel, [0, 2, 4])

    def test_a_drag_cannot_pick_up_a_hidden_chunk(self):
        visible = [0, 2, 4]
        sel, _ = resolve_chunk_selection(visible, [0], 0, 4, self.NONE,
                                         extending=True)
        self.assertEqual(sel, [0, 2, 4])

    def test_clicking_a_chunk_that_is_gone_prunes_only(self):
        visible = [0, 2]
        sel, anchor = resolve_chunk_selection(visible, [0, 1], 1, 1, self.NONE)
        self.assertEqual(sel, [0])
        self.assertIsNone(anchor)


class _StubEvent:
    """Enough of a QMouseEvent for the widget-resolution path."""

    def globalPosition(self):
        class _P:
            def toPoint(self_inner):
                return QPoint(0, 0)
        return _P()


class _FakeResponse:
    def __init__(self, success=True, answer="", error=None):
        self.success = success
        self.answer = answer
        self.error = error


class AnswerCardWidgetTest(unittest.TestCase):
    def test_error_text_is_escaped_not_interpreted(self):
        card = PixelAnswerCard("q", "10:00:00")
        card.set_error("<script>boom</script>")
        self.assertIn("&lt;script&gt;", card.body_label.text())

    def test_set_answer_hides_the_retry_button_again(self):
        card = PixelAnswerCard("q", "10:00:00")
        card.set_error("nope")
        card.set_answer("fine")
        self.assertFalse(card.retry_button.isVisibleTo(card))


if __name__ == "__main__":
    unittest.main()
