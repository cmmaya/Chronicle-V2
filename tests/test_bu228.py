"""BU228 Custom answer modes: storage, migration, service wiring, chips, Settings card."""
import os
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from src.app.companion import CompanionBridge
from src.app.companion.chat_view import ChatView
from src.assistant import answer_modes as am
from tests.test_bu227 import FakeManager, FakeService, FakeShell, _wait, db  # noqa: F401


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _coach(**kw):
    return am.AnswerMode(**dict(dict(id="coach", name="Interview coach",
                                     instructions="Coach me like an interviewer.",
                                     sources=["transcript"],
                                     model="openai/gpt-oss-20b"), **kw))


# -- storage and migration ---------------------------------------------------------

def test_malformed_prefs_fall_back_to_builtins():
    for bad in (None, {}, {"answer_modes": "x"}, {"answer_modes": [1, {"id": ""}, {"name": "n"}]}):
        assert [m.id for m in am.load_modes(bad)] == ["research_helper", "chronicle_assistant", "concise_helper"]
    assert am.default_mode_id({"answer_mode_default": "gone"}) == "research_helper"


def test_builtins_are_the_assistants():
    from src.config import ASSISTANT_AGENTS
    modes = {m.id: m for m in am.builtin_modes()}
    assert set(modes) == set(ASSISTANT_AGENTS["agents"])
    assert modes["concise_helper"].name == "Concise Helper" and modes["concise_helper"].builtin
    assert modes["research_helper"].instructions == \
        ASSISTANT_AGENTS["agents"]["research_helper"]["system_instruction"]
    assert "general" not in modes["concise_helper"].sources


def test_old_transcripts_and_general_modes_are_dropped():
    old = am.save_values([am.AnswerMode("transcripts", "Transcripts"), am.AnswerMode("general", "General"),
                          _coach()], "general", "general")
    assert [m.id for m in am.load_modes(old)] == ["research_helper", "chronicle_assistant", "concise_helper"] + ["coach"]
    assert am.default_mode_id({"live_qa_answer_mode": "general"}) == "research_helper"
    assert am.auto_mode_id({"live_qa_answer_mode": "general"}) == "concise_helper"
    prefs = {"live_qa_answer_mode": "general"}
    assert am.auto_answer_mode(lambda k, d=None: prefs.get(k, d)).id == "concise_helper"


def test_modes_become_assistant_agents():
    registry = am.agent_registry(am.save_values(am.builtin_modes() + [_coach()]))
    assert registry["coach"]["system_instruction"].startswith("Coach me like an interviewer.")
    assert registry["coach"]["sources"] == ("transcript",) and registry["coach"]["max_tokens"] is None
    assert registry["coach"]["answer_model"] == "openai/gpt-oss-20b"
    assert registry["concise_helper"]["label"] == "Concise Helper"


def test_crud_reorder_persist_and_last_mode_kept():
    modes = am.builtin_modes() + [_coach()]
    values = am.save_values(modes, "coach", "coach")
    loaded = am.load_modes(values)
    assert [m.id for m in loaded] == ["research_helper", "chronicle_assistant", "concise_helper"] + ["coach"]
    assert loaded[3].sources == ["transcript"] and loaded[3].model == "openai/gpt-oss-20b"
    loaded.insert(0, loaded.pop(3))
    assert [m.id for m in am.load_modes(am.save_values(loaded))] == ["coach"] + ["research_helper", "chronicle_assistant", "concise_helper"]
    assert not am.can_delete(loaded[:1])
    with pytest.raises(ValueError):
        am.save_values([])


def test_build_instructions_carries_sources_and_model():
    kwargs = am.build_instructions(_coach())
    assert kwargs["system_instruction"].startswith("Coach me like an interviewer.")
    assert "only from the session material" in kwargs["system_instruction"]
    assert kwargs["use_context"] is True and kwargs["sources"] == ("transcript",)
    assert kwargs["max_tokens"] is None and kwargs["model"] == "openai/gpt-oss-20b"
    # An old stored "length" is ignored: how long to answer goes in the instructions.
    assert am.load_modes({"answer_modes": [dict(_coach().to_dict(), length="short")]})[0].id == "coach"
    general = am.build_instructions(am.AnswerMode("g", "G", "x", ["general"]))
    assert general["use_context"] is False and general["model"] is None


def test_unchecked_sources_are_excluded_by_the_service():
    from src.assistant.service import AssistantAnswerService

    class Tools:
        def get_session_context(self, *a, **k):
            return {"transcripts": [{"text": "secret transcript"}], "screenshots": []}

    class Db:
        loaded = 0

        def get_session_documents(self, sid):
            Db.loaded += 1
            return []

    service = AssistantAnswerService.__new__(AssistantAnswerService)
    service._tools, service._db = Tools(), Db()
    service._last_documents, service._last_screenshot_ids = {}, set()
    service._question_evidence_prompt = lambda c: "secret transcript"
    service._session_background_prompt = lambda c: ""
    service._sources = {"documents"}
    assert "secret" not in "".join(service._get_single_session_context(1, "q"))
    assert Db.loaded == 1
    service._sources = {"transcript"}
    assert "secret" in "".join(service._get_single_session_context(1, "q"))
    assert Db.loaded == 1


# -- companion -----------------------------------------------------------------------

@pytest.fixture
def setup(app, db):  # noqa: F811
    session_id = db.create_session("Standup", datetime.now())
    service = FakeService(db, session_id)
    bridge = CompanionBridge(FakeManager(db), assistant_service=service)
    modes = am.builtin_modes() + [_coach()] + [_coach(id=f"m{i}", name=f"Mode {i}") for i in range(3)]
    for key, value in am.save_values(modes, "coach").items():
        bridge.set_pref(key, value)
    chat = ChatView()
    chat.attach(bridge, FakeShell())
    chat.set_session(session_id)
    return chat, bridge, service


def test_companion_picker_offers_the_answer_modes(app, setup):
    chat, bridge, service = setup
    # The same list as the main window's answer box: the assistants and the user's own.
    assert [c[0] for c in chat.choices()][:4] == [f"agent:{i}" for i in ["research_helper", "chronicle_assistant", "concise_helper"] + ["coach"]]
    assert chat.agent_id == "coach"  # the mode chosen in the main window
    entry = chat.ask("How did I do?")
    _wait(app, chat, entry)
    assert service.calls[-1]["agent_id"] == chat.agent_id


def test_ai_hint_and_scroll_to_entry(app, setup):
    chat, bridge, _ = setup
    opened = []
    bridge.open_main_window = lambda: opened.append(True)
    chat.set_ai_hint("Add an AI key in Settings → AI to get answers")
    assert chat.ai_hint.isVisibleTo(chat)
    chat.ai_hint.click()
    assert opened == [True]
    chat.set_ai_hint("")
    assert not chat.ai_hint.isVisibleTo(chat)

    entry = chat.post_auto_answer("Q?", "10:00")
    chat.scroll_to_entry(entry)
    assert entry.property("flash") is True


# -- settings card ---------------------------------------------------------------------

class Host(QMainWindow):
    def __init__(self):
        super().__init__()
        self.prefs = {"live_qa_answer_mode": "general"}
        self.reloaded = 0

    def _read_preferences(self):
        return dict(self.prefs)

    def _update_preferences(self, values):
        self.prefs.update(values)

    def _reload_answer_mode_chips(self):
        self.reloaded += 1


def test_settings_card_crud(app):
    from src.app.settings_dialog import _AnswerModesCard

    host = Host()
    card = _AnswerModesCard(host)
    assert [m.id for m in card.modes] == ["research_helper", "chronicle_assistant", "concise_helper"]  # Transcripts/General are gone
    assert card.auto_id == "concise_helper"
    card.add_mode()
    card.name_input.setText("Interview coach")
    card.instructions_input.setPlainText("Coach me.")
    card.source_boxes["general"].setChecked(False)
    card.save_current()
    saved = am.load_modes(host.prefs)
    assert saved[-1].name == "Interview coach" and "general" not in saved[-1].sources
    card.use_for_auto()
    assert host.prefs[am.AUTO_PREF] == saved[-1].id
    card.move(3, 0)
    assert am.load_modes(host.prefs)[0].name == "Interview coach"
    card.duplicate_mode()
    assert len(am.load_modes(host.prefs)) == 5
    while len(card.modes) > 1:
        card.list.setCurrentRow(0)
        card.delete_mode()
    card.delete_mode()
    assert len(am.load_modes(host.prefs)) == 1 and "at least one" in card.status_label.text()
    assert host.reloaded > 0



def test_a_modes_model_beats_the_per_feature_model(monkeypatch):
    import asyncio

    from tests.test_bu145 import RECORDED, _db, _service
    service = _service(_db(RECORDED), monkeypatch)
    service.set_answer_modes(am.agent_registry(am.save_values(am.builtin_modes() + [_coach()])))
    calls = []

    async def fake_call(messages, **kwargs):
        calls.append(kwargs)
        return "ok"

    service._call_openrouter_async = fake_call
    for mode_id in ("coach", "research_helper"):
        asyncio.run(service.ask_async("q?", agent_id=mode_id, explicit_scope="current_session",
                                      active_session_id=1, persist=False))
    # The mode's own model runs, and no per-feature model can replace it.
    assert calls[0]["model"] == "openai/gpt-oss-20b" and calls[0]["task"] is None
    # No model on the mode: the AI page decides (per-feature, else global).
    assert calls[1]["model"] is None and calls[1]["task"] == "assistant"
