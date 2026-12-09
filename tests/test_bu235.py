"""BU235: describe screenshots before the summary."""

import json
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

from src import config
from src.app import templates_dialog
from src.app.session_manager import SessionManager
from src.app.templates_dialog import TemplateSessionManager
from src.screenshots import context_generator as cg
from src.storage.database import Database
from src.summarization.generator import SummaryGenerator
from src.summarization.templates import (
    SCREENSHOTS_HEADING, TemplateRegistry, generate_template_summary, screenshots_block,
)

START = datetime(2026, 10, 2, 9, 0, 0)
RealGenerator = cg.ScreenshotContextGenerator


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def session(db, tmp_path):
    session_id = db.create_session("Physics", START)
    t0 = int(START.timestamp())
    db.add_transcript(session_id, datetime.fromtimestamp(t0 + 60), "Now look at this slide", "microphone")
    with db.connection as conn:
        for offset, name, summary in ((125, "b.png", None), (65, "a.png", None),
                                      (200, "c.png", "Already described: Gantt chart")):
            path = tmp_path / name
            path.write_bytes(b"png")
            conn.execute("INSERT INTO screenshots (session_id, timestamp, filepath, ai_summary) VALUES (?, ?, ?, ?)",
                         (session_id, t0 + offset, str(path), summary))
    return session_id


class FakeVision:
    def __init__(self, fail=(), delay=None):
        self.calls, self.fail, self.delay = [], set(fail), delay
        self.release = threading.Event()

    def generate_context(self, path, summary, excerpt, store=True):
        self.calls.append((path.rsplit("/", 1)[-1], summary, excerpt))
        if self.delay is not None:
            self.release.wait(self.delay)
        if path.endswith(tuple(self.fail)):
            raise cg.ScreenshotContextGeneratorError("model cannot read images")
        return {"summary": f"Slide {path[-5]} shows F = m·a", "visible_text": ["F = m·a"], "keywords": []}

    def __init_store__(self, db):
        self.store = RealGenerator(db)

    def _store_context(self, path, context):
        self.store._store_context(path, context)


def vision(db, **kwargs):
    fake = FakeVision(**kwargs)
    fake.__init_store__(db)
    return fake


def test_undescribed_screenshots_are_described_and_described_ones_skipped(db, session):
    fake = vision(db)
    progress = []
    note = cg.describe_missing_screenshots(db, session, progress=lambda *p: progress.append(p), generator=fake)
    assert note is None
    assert sorted(call[0] for call in fake.calls) == ["a.png", "b.png"]
    assert all(call[1] is None and "look at this slide" in call[2] for call in fake.calls)
    assert progress[0] == (0, 2) and progress[-1] == (2, 2)
    summaries = {row["filepath"].rsplit("/", 1)[-1]: row["ai_summary"] for row in db.get_screenshots(session)}
    assert summaries == {"a.png": "Slide a shows F = m·a", "b.png": "Slide b shows F = m·a",
                         "c.png": "Already described: Gantt chart"}
    assert cg.describe_missing_screenshots(db, session, generator=vision(db)) is None  # nothing left


def test_failures_and_time_limit_never_block(db, session):
    assert cg.describe_missing_screenshots(db, session, generator=vision(db, fail=["a.png", "b.png"])) \
        == cg.IMAGE_BLIND_MESSAGE
    slow = vision(db, delay=5)
    note = cg.describe_missing_screenshots(db, session, generator=slow, time_limit=0.2)
    slow.release.set()
    assert note == cg.IMAGE_BLIND_MESSAGE
    note = cg.describe_missing_screenshots(db, session, generator=vision(db, fail=["a.png"]))
    assert note.startswith("1 of 2 screenshots could not be described")


def test_screenshots_block_in_time_order_and_capped():
    rows = [{"timestamp": 1125, "ai_summary": "Second " + "x" * 400},
            {"timestamp": 1065, "ai_summary": "", "visible_text": json.dumps(["E = mc²", "Slide 4"])},
            {"timestamp": 1300, "ai_summary": None}]
    block = screenshots_block(rows, session_start=1000)
    lines = block.splitlines()
    assert lines[0] == SCREENSHOTS_HEADING
    assert lines[1] == "[01:05] E = mc²; Slide 4"
    assert lines[2].startswith("[02:05] Second x") and lines[2].endswith("…") and len(lines[2]) < 320
    assert len(lines) == 3
    many = screenshots_block([{"timestamp": n, "ai_summary": "y" * 290} for n in range(100)], 0)
    assert len(many) <= 4000
    assert screenshots_block([], 0) == "" and screenshots_block([{"timestamp": 1}], 0) == ""


def calls_to_generate(monkeypatch):
    calls = []

    def generate(self, transcript, template, context):
        calls.append(template)
        return {"content": "1. Overview\nDone", "model_used": "fake"}
    monkeypatch.setattr(SummaryGenerator, "generate", generate)
    monkeypatch.setattr("src.app.session_manager.index_session_content", lambda *_: None)
    monkeypatch.setattr(templates_dialog, "index_session_content", lambda *_: None)
    monkeypatch.setattr("src.summarization.action_items.extract_after_summary", lambda *_: None)
    return calls


def manager_with(db, monkeypatch, switch):
    manager = object.__new__(TemplateSessionManager)
    manager.db = db
    manager.statuses = []
    manager._update_status = lambda message, is_error=False: manager.statuses.append(message)
    monkeypatch.setattr(SessionManager, "_audio_preference",
                        staticmethod(lambda key, default: switch if key == cg.DESCRIBE_BEFORE_SUMMARY else default))
    return manager


def test_summary_prompt_has_screenshots_only_when_switch_on(db, session, monkeypatch):
    calls = calls_to_generate(monkeypatch)
    manager_with(db, monkeypatch, False)._summarize(session)
    assert calls[-1] == TemplateRegistry.FULL  # switch off: prompt unchanged

    manager_with(db, monkeypatch, True)._summarize(session)
    user = calls[-1].user_template
    assert user.index("{transcript}{context}") < user.index(SCREENSHOTS_HEADING) < user.index("1. Overview")
    assert "[03:20] Already described: Gantt chart" in user
    assert calls[-1].system_prompt == TemplateRegistry.FULL.system_prompt

    template_id = db.save_template({"name": "Standup", "sections": [{"title": "Notes"}]})
    record = db.get_template(template_id)
    assert SCREENSHOTS_HEADING not in generate_template_summary(db, session, record) and \
        SCREENSHOTS_HEADING not in calls[-1].user_template
    generate_template_summary(db, session, record, screenshots=True)
    assert "[03:20] Already described: Gantt chart" in calls[-1].user_template


def test_regenerate_uses_stored_descriptions_and_describes_only_when_on(db, session, monkeypatch):
    calls = calls_to_generate(monkeypatch)
    described = []
    monkeypatch.setattr(cg, "describe_missing_screenshots", lambda *a, **k: described.append(a) or None)
    template_id = db.list_templates()[0]["id"]
    manager_with(db, monkeypatch, False).summarize_with_template(session, template_id)
    assert not described and "Gantt chart" in calls[-1].user_template
    manager_with(db, monkeypatch, True).summarize_with_template(session, template_id)
    assert len(described) == 1


def test_vision_failure_still_stores_summary_with_message(db, session, monkeypatch):
    calls_to_generate(monkeypatch)
    monkeypatch.setattr(cg, "ScreenshotContextGenerator", lambda db: vision(db, fail=["a.png", "b.png"]))
    manager = manager_with(db, monkeypatch, True)
    note = manager._describe_screenshots(session)
    assert note == cg.IMAGE_BLIND_MESSAGE
    assert manager.statuses[-1] == "Describing screenshots 2/2…"
    manager._summarize(session)
    assert db.current_summary(session)["content"] == "1. Overview\nDone"


def test_default_follows_local_or_cloud_service(monkeypatch):
    monkeypatch.setattr(config, "_ai_provider", "ollama")
    assert cg.describe_before_summary() is True and cg.describe_before_summary(False) is False
    monkeypatch.setattr(config, "_ai_provider", "lmstudio")
    assert cg.describe_before_summary() is True
    monkeypatch.setattr(config, "_ai_provider", "openrouter")
    assert cg.describe_before_summary() is False and cg.describe_before_summary(True) is True
    monkeypatch.setattr(config, "_ai_provider", "custom")
    monkeypatch.setitem(config.AI_BASE_URLS, "custom", "http://localhost:9000/v1")
    assert cg.describe_before_summary() is True
    monkeypatch.setitem(config.AI_BASE_URLS, "custom", "https://ai.example.com/v1")
    assert cg.describe_before_summary() is False


def test_summary_page_switch(db, monkeypatch):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "_ai_provider", "openrouter")
    prefs = {}
    window = SimpleNamespace(session_manager=SimpleNamespace(db=db),
                             _get_preference=lambda key, default=None: prefs.get(key, default),
                             _set_preference=prefs.__setitem__)
    page = templates_dialog.TemplatesPage(window)
    assert page.describe_screenshots is not None and not page.describe_screenshots.isChecked()
    page.describe_screenshots.toggle()
    assert prefs == {cg.DESCRIBE_BEFORE_SUMMARY: True}
    monkeypatch.setattr(config, "_ai_provider", "ollama")
    assert templates_dialog.TemplatesPage(SimpleNamespace(
        session_manager=SimpleNamespace(db=db), _get_preference=lambda key, default=None: default,
        _set_preference=lambda *a: None)).describe_screenshots.isChecked()
    app.processEvents()
