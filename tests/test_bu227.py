"""BU227 Companion Chat view: streamed answers, mode chips, entry kinds, unread."""
import os
import time
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from src.app.companion import CompanionBridge
from src.app.companion.chat_view import (EXPLAIN_PROMPT, MODE_PREF, ChatView, answer_modes)
from src.assistant.service import AnswerResponse
from src.storage.database import Database


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


class FakeService:
    """Streams two deltas and persists like AssistantAnswerService."""

    def __init__(self, db, session_id):
        self.db, self.session_id, self.calls = db, session_id, []

    async def ask_async(self, question, on_delta=None, conversation_id=None, use_context=True,
                        persist=True, **kwargs):
        self.calls.append(dict(question=question, use_context=use_context, persist=persist,
                               conversation_id=conversation_id, **kwargs))
        for part in ("We ship ", "Friday at 10:01."):
            if on_delta:
                on_delta(part)
        answer = "We ship Friday at 10:01."
        conv = conversation_id or self.db.get_or_create_conversation(self.session_id)
        self.db.add_message(conv, "user", question)
        self.db.add_message(conv, "assistant", answer)
        self.db.release_thread_connection() if hasattr(self.db, "release_thread_connection") else None
        return AnswerResponse(success=True, answer=answer, conversation_id=conv, screenshot_refs=[7])


class FakeManager:
    def __init__(self, db):
        self.db = db

    def get_active_session(self):
        return None


class FakeShell:
    def __init__(self):
        self.current = "notes"
        self.shown = []

    def current_view_name(self):
        return self.current

    def show_view(self, name):
        self.shown.append(name)
        self.current = name
        return True

    def view(self, name):
        return None


@pytest.fixture
def setup(app, db):
    session_id = db.create_session("Standup", datetime.now())
    service = FakeService(db, session_id)
    bridge = CompanionBridge(FakeManager(db), assistant_service=service)
    shell = FakeShell()
    chat = ChatView()
    chat.attach(bridge, shell)
    chat.set_session(session_id)
    return chat, bridge, service, shell, session_id


def _wait(app, chat, entry):
    chat.wait_for_answers()
    deadline = time.time() + 5
    while not entry.done and time.time() < deadline:
        app.processEvents()
    assert entry.done


def test_ask_streams_and_is_stored_in_the_session_conversation(app, db, setup):
    chat, bridge, service, shell, session_id = setup
    entry = chat.ask("When do we ship?")
    _wait(app, chat, entry)
    assert entry.text == "We ship Friday at 10:01." and entry.error is None
    assert 'href="t:10:01"' in entry.answer_label.text()
    assert "View screenshot #7" in entry.answer_label.text()
    assert service.calls[0]["explicit_scope"] == "current_session"
    assert service.calls[0]["active_session_id"] == session_id
    conv = db.get_conversation_for_session(session_id)
    assert [m["content"] for m in db.get_messages(conv["id"])][0] == "When do we ship?"
    # Reopening the session shows the stored conversation.
    again = ChatView()
    again.attach(bridge, shell)
    again.set_session(session_id)
    assert len(again.entries) == 1 and again.entries[0].text == "We ship Friday at 10:01."
    # Follow-ups continue the same conversation.
    second = chat.ask("And then?")
    _wait(app, chat, second)
    assert service.calls[1]["conversation_id"] == conv["id"]


def test_answer_type_picker_lists_agents_then_modes_and_is_remembered(app, setup):
    chat, bridge, service, shell, _ = setup
    from src.config import ASSISTANT_AGENTS
    types = [c[0] for c in chat.choices()]
    agents = [f"agent:{k}" for k in ASSISTANT_AGENTS["agents"]]
    assert types[:len(agents)] == agents
    assert types[len(agents):] == ["mode:transcripts", "mode:general"]
    # Default: the main window's default agent.
    assert chat.answer_type == f"agent:{ASSISTANT_AGENTS['default']}"
    assert "Research Helper" in chat.type_button.text()

    chat.set_mode("general")
    assert bridge.get_pref(MODE_PREF) == "general"
    entry = chat.ask("What is a heap?")
    _wait(app, chat, entry)
    assert service.calls[-1]["use_context"] is False
    fresh = ChatView()
    fresh.attach(bridge, shell)
    assert fresh.mode == "general" and "General" in fresh.type_button.text()


def test_agent_answers_like_the_main_window_with_documents(app, setup):
    chat, bridge, service, shell, _ = setup
    chat.set_agent("concise_helper")
    entry = chat.ask("What is the topic?")
    _wait(app, chat, entry)
    call = service.calls[-1]
    assert call["agent_id"] == "concise_helper"
    assert call.get("system_instruction") is None and call.get("sources") is None
    assert call["use_context"] is True

def test_auto_answer_and_explain_labels_and_unread(app, setup):
    chat, bridge, service, shell, _ = setup
    counts = []
    chat.unread_changed.connect(counts.append)
    auto = chat.post_auto_answer("When is the deadline?", "10:05")
    assert auto.label.text() == "Heard in meeting · 10:05"
    auto.append("Next ")
    auto.append("week.")
    auto.finish(None)
    assert auto.text == "Next week." and auto.done
    explain = chat.explain("quicksort pivot", [])
    assert explain.label.text() == "Explain: quicksort pivot"
    _wait(app, chat, explain)
    assert service.calls[-1]["question"].startswith(EXPLAIN_PROMPT)
    assert counts[-1] == 2
    shell.current = "chat"
    chat.activated()
    assert counts[-1] == 0
    chat.ask("Seen right away?")
    assert counts[-1] == 0
    chat.wait_for_answers()


def test_cancel_and_failure_show_one_line_with_retry(app, setup):
    chat, bridge, service, shell, _ = setup
    entry = chat.ask("Long one")
    entry.stop_button.click()
    assert entry.cancelled and entry.error == "Stopped." and not entry.retry_button.isHidden()
    chat.wait_for_answers()
    app.processEvents()
    assert entry.text == "" or entry.error == "Stopped."
    bridge.assistant_service = None
    failed = chat.ask("No service")
    assert failed.done and "assistant" in failed.error.lower()


def test_time_link_switches_to_transcript(app, setup):
    chat, bridge, service, shell, _ = setup
    chat._on_link("t:10:01")
    assert shell.shown == ["transcript"]
