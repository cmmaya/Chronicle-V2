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
                                     sources=["transcript"], length="short",
                                     model="openai/gpt-oss-20b"), **kw))


# -- storage and migration ---------------------------------------------------------

def test_malformed_prefs_fall_back_to_builtins():
    for bad in (None, {}, {"answer_modes": "x"}, {"answer_modes": [1, {"id": ""}, {"name": "n"}]}):
        assert [m.id for m in am.load_modes(bad)] == ["transcripts", "general"]
    assert am.default_mode_id({"answer_mode_default": "gone"}) == "transcripts"


def test_migration_from_old_prefs():
    assert am.default_mode_id({"live_qa_answer_mode": "general"}) == "general"
    assert am.default_mode_id({"companion_chat_mode": "general"}) == "general"
    assert am.auto_mode_id({"live_qa_answer_mode": "general"}) == "general"
    prefs = {"live_qa_answer_mode": "general"}
    assert am.auto_answer_mode(lambda k, d=None: prefs.get(k, d)).id == "general"


def test_crud_reorder_persist_and_last_mode_kept():
    modes = am.builtin_modes() + [_coach()]
    values = am.save_values(modes, "coach", "coach")
    loaded = am.load_modes(values)
    assert [m.id for m in loaded] == ["transcripts", "general", "coach"]
    assert loaded[2].length == "short" and loaded[2].sources == ["transcript"]
    loaded.insert(0, loaded.pop(2))
    assert [m.id for m in am.load_modes(am.save_values(loaded))] == ["coach", "transcripts", "general"]
    assert not am.can_delete(loaded[:1])
    with pytest.raises(ValueError):
        am.save_values([])


def test_build_instructions_carries_sources_length_model():
    kwargs = am.build_instructions(_coach())
    assert kwargs["system_instruction"].startswith("Coach me like an interviewer.")
    assert "only from the session material" in kwargs["system_instruction"]
    assert kwargs["use_context"] is True and kwargs["sources"] == ("transcript",)
    assert kwargs["max_tokens"] == 250 and kwargs["model"] == "openai/gpt-oss-20b"
    general = am.build_instructions(am.builtin("general"))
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


def test_companion_chips_reflect_the_list_and_reach_the_service(app, setup):
    chat, bridge, service = setup
    modes = [c[0] for c in chat.choices() if c[0].startswith("mode:")]
    assert modes == ["mode:transcripts", "mode:general", "mode:coach", "mode:m0", "mode:m1", "mode:m2"]
    chat.set_mode("coach")
    assert chat.mode == "coach"
    entry = chat.ask("How did I do?")
    _wait(app, chat, entry)
    call = service.calls[-1]
    assert call["sources"] == ("transcript",) and call["max_tokens"] == 250
    assert call["model"] == "openai/gpt-oss-20b"
    chat.set_mode("m2")
    assert "Mode 2" in chat.type_button.text()
    assert bridge.get_pref(am.DEFAULT_PREF) == "m2"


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
    assert card.auto_id == "general"  # migrated
    card.add_mode()
    card.name_input.setText("Interview coach")
    card.instructions_input.setPlainText("Coach me.")
    card.source_boxes["general"].setChecked(False)
    card.save_current()
    saved = am.load_modes(host.prefs)
    assert saved[-1].name == "Interview coach" and "general" not in saved[-1].sources
    card.use_for_auto()
    assert host.prefs[am.AUTO_PREF] == saved[-1].id
    card.move(2, 0)
    assert am.load_modes(host.prefs)[0].name == "Interview coach"
    card.duplicate_mode()
    assert len(am.load_modes(host.prefs)) == 4
    while len(card.modes) > 1:
        card.list.setCurrentRow(0)
        card.delete_mode()
    card.delete_mode()
    assert len(am.load_modes(host.prefs)) == 1 and "at least one" in card.status_label.text()
    assert host.reloaded > 0
