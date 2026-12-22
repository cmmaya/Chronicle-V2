"""Editorial chat, evidence presentation and its provenance boundary."""
from datetime import datetime
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from src.app import theme

if os.getenv("BU260_CAPTURE_DIR"):
    theme.activate(os.getenv("BU260_CAPTURE_MODE", "light"))

from src.app.companion.auto_answer import _default_answer_thread
from src.app.companion.chat_view import ChatEntry
from src.app.window import AssistantQueryThread
from src.app.pixel_widgets import aligned_bubble, bubble_of_row, chat_markdown_to_html
from src.assistant import answer_modes as modes
from test_bu224 import host
from test_bu259 import app, base_app
from tests.theme_harness import ran_in_fresh_qt


@pytest.fixture(autouse=True)
def gui_for_inline_pills(base_app):
    """Font metrics and painted rich-text objects require a GUI application."""
    return base_app


EXAMPLE = """# Release readiness

The rollout stays **staged** until both teams finish their checks.

> [Transcript: Design & QA] 00:02:15, 00:03:00–00:03:18
> “We’ll move to the next stage when the review is complete.”
> “Make sure the mobile team signs off first.”

The first checkpoint is 10:20 on Tuesday.

> [Transcript: Operations – Montréal] 00:07:48
> “Then we hand the release to operations.”

The runbook lists the remaining checks."""


def render(text, presentation=modes.TRANSCRIPT_EVIDENCE):
    return chat_markdown_to_html(text, presentation)


def test_groups_preserve_order_and_literal_quote_markup():
    text = EXAMPLE.replace("mobile team", "**mobile** <team>")
    html = render(text)
    assert html.count("data:image/png;base64,") == 3
    assert "<b>staged</b>" in html
    assert "Design &amp; QA" in html
    assert "00:03:00–00:03:18" in html
    assert "**mobile** &lt;team&gt;" in html
    assert "Operations – Montréal" in html
    assert html.index("Design &amp; QA") < html.index("<i>“We’ll")
    assert html.index("first.”</i>") < html.index("10:20") < html.index("Operations")
    assert html.index("Operations") < html.index("hand the release")
    assert html.index("hand the release") < html.index("runbook")


@pytest.mark.parametrize("text", [
    'The deadline is 00:03:00. The phrase "all clear" was an idiom.',
    '> [Transcript: Session] 00:76:12\n> Quote',
    '> [Transcript: Session] 00:06:12, timely\n> Quote',
    '> [Transcript: ] 00:06:12\n> Quote',
    '> [Document: Syllabus] 00:06:12\n> Quote',
    'Here is the example: `> [Transcript: Session] 00:06:12`',
    '    > [Transcript: Session] 00:06:12',
    '```markdown\n> [Transcript: Session] 00:06:12\n> Quote\n```',
    '~~~~md\n~~~\n> [Transcript: Session] 00:06:12\n~~~\n~~~~',
])
def test_prose_documents_code_and_malformed_groups_are_not_evidence(text):
    html = render(text)
    assert "data:image/png;base64," not in html
    assert "<i>" not in html


def test_unknown_and_custom_mode_fall_back():
    for unknown in (None, "chronicle_assistant", "transcript_evidence_v2"):
        html = render(EXAMPLE, unknown)
        assert "data:image/png;base64," not in html
        assert "Transcript: Design &amp; QA" in html
    custom = modes.AnswerMode("custom", "Custom", instructions="Use my layout.")
    edited = modes.builtin("chronicle_assistant")
    edited.instructions = "Use a table."
    no_transcript = modes.builtin("concise_helper")
    no_transcript.sources = [modes.SOURCE_DOCUMENTS]
    for mode in (custom, edited, no_transcript):
        assert modes.evidence_presentation(mode) is None
        assert "[Transcript: Meeting Name]" not in modes.build_instructions(mode)["system_instruction"]
    registry = modes.agent_registry({})
    assert all(agent["presentation"] == modes.TRANSCRIPT_EVIDENCE for agent in registry.values())
    assert all("[Transcript: Meeting Name]" in agent["system_instruction"] for agent in registry.values())


def test_streaming_entry_keeps_screenshot_and_evidence_links(app):
    entry = ChatEntry("<img src='not-a-file'>")
    entry.presentation = modes.TRANSCRIPT_EVIDENCE
    entry.append("> [Transcript: Session] 00:0")
    assert "data:image/png;base64," not in entry.answer_label.text()
    entry.append("2:15\n> “Keep <this> wording.”")
    assert 'href="t:00:02:15"' in entry.answer_label.text()
    entry.finish(SimpleNamespace(answer=EXAMPLE, screenshot_refs=[7]))
    assert 'href="shot:7"' in entry.answer_label.text()
    assert 'href="t:00:03:00"' in entry.answer_label.text()
    assert entry.question_label.textFormat() == Qt.PlainText


def test_dispatch_carries_builtin_provenance_for_streaming_modes():
    registry = modes.agent_registry({})
    service = SimpleNamespace(_agents=registry)
    thread = AssistantQueryThread(service, "Question", "research_helper", "current_session",
                                  1, 1, None, stream=True)
    assert thread.presentation == modes.TRANSCRIPT_EVIDENCE
    bridge = SimpleNamespace(assistant_service=service, get_pref=lambda key, default: default)
    auto = _default_answer_thread(bridge, "Question", "concise_helper", 1)
    assert auto.presentation == modes.TRANSCRIPT_EVIDENCE and auto.stream and not auto.persist
    assert "[Transcript: Meeting Name]" in auto.system_instruction
    overridden = AssistantQueryThread(service, "Question", "research_helper", "current_session",
                                      1, 1, None, system_instruction="Custom format", stream=True)
    assert overridden.presentation is None


def test_legacy_companion_linking_skips_inline_and_fenced_code(app):
    entry = ChatEntry("Question")
    entry.append("At 10:20. Use `00:04:12` as the sample.\n```text\n20:20\n```")
    assert 'href="t:10:20"' in entry.answer_label.text()
    assert 'href="t:00:04:12"' not in entry.answer_label.text()
    assert 'href="t:20:20"' not in entry.answer_label.text()


def test_stored_history_only_uses_explicit_message_provenance(request, tmp_path, monkeypatch):
    if ran_in_fresh_qt(request.node.nodeid, tmp_path / "render"):
        return
    host = request.getfixturevalue("host")
    db = host.session_manager.db
    cid = db.create_conversation(None, "Saved evidence")
    db.add_message(cid, "user", EXAMPLE)
    db.add_message(cid, "assistant", EXAMPLE)
    saved = db.get_messages(cid)
    assert [message["content"] for message in saved] == [EXAMPLE, EXAMPLE]

    def reloaded_rows():
        host._load_conversation(cid)
        return {widget.property("role"): bubble_of_row(widget)
                for i in range(host._answer_layout.count() - 1)
                if (widget := host._answer_layout.itemAt(i).widget()) is not None}

    rows = reloaded_rows()
    assert all("data:image/png;base64," not in bubble.label.text() for bubble in rows.values())
    saved[0]["presentation"] = modes.TRANSCRIPT_EVIDENCE
    saved[1]["presentation"] = modes.TRANSCRIPT_EVIDENCE
    monkeypatch.setattr(db, "get_messages", lambda _id: saved)
    rows = reloaded_rows()
    assert "data:image/png;base64," not in rows["user"].label.text()
    assert rows["assistant"].label.text().count("data:image/png;base64,") == 3


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_qt_chat_fonts_wrap_layout_and_preserve_hover(request, tmp_path, mode):
    if ran_in_fresh_qt(request.node.nodeid, tmp_path / "render"):
        return
    app = request.getfixturevalue("app")
    host = request.getfixturevalue("host")
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host._show_workspace("chat")
    user = bubble_of_row(host._add_message_to_conversation(
        "user", "What did the teams decide about the rollout?",
        sent_at=datetime(2024, 6, 15, 9, 32, 17).timestamp()))
    host._add_message_to_conversation("assistant", "Thinking...")
    host._replace_thinking_message(EXAMPLE + "\n\n— via Specific Session — Design & QA",
                                   presentation=modes.TRANSCRIPT_EVIDENCE)
    answer = bubble_of_row(host._answer_layout.itemAt(host._answer_layout.count() - 2).widget())
    transcript_row = aligned_bubble("A transcript passage.")
    transcript = bubble_of_row(transcript_row)
    capture_dir = os.getenv("BU260_CAPTURE_DIR")

    for width in (1240, 760):
        host.resize(width, 960 if capture_dir else 860)
        QTest.qWait(60)
        assert user.label.font().pixelSize() == answer.label.font().pixelSize()
        assert 17 <= answer.label.font().pixelSize() <= 18
        assert "font-size: 18px" not in transcript.label.styleSheet()
        assert user.toolTip() == user.label.toolTip() == "Sent Jun 15, 2024 at 09:32:17"
        assert user.label.textInteractionFlags() & Qt.TextSelectableByMouse
        assert user.width() <= host._answer_scroll_area.viewport().width()
        assert answer.label.height() >= answer.label.heightForWidth(answer.label.width())
        assert answer.footer_label.text() == "via Specific Session · Design & QA"
        assert answer.label.text().count("data:image/png;base64,") == 3
        if capture_dir:
            host._answer_scroll_area.verticalScrollBar().setValue(0)
            app.processEvents()
            path = Path(capture_dir) / f"chat-{mode}-{width}.png"
            assert host.grab().save(str(path))
