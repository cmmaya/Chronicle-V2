"""BU198: action items - parsing, relative dates, CRUD, extraction, MCP and export."""
import json
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from src.export import exporter
from src.mcp_server import server as mcp
from src.storage.database import SCHEMA_VERSION, Database
from src.summarization import action_items as ai

START = datetime(2026, 12, 7, 10, 0)  # a Monday


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def env(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    db.connect()
    sid = db.create_session("Sprint planning", START, status="stopped")
    db.add_transcript(sid, START + timedelta(seconds=5), "Ana, please send the draft by next Friday.", "mic")
    db.add_transcript(sid, START + timedelta(seconds=40), "I will book the room tomorrow.", "mic")
    yield db, sid, str(tmp_path / "t.db")
    db.disconnect()


# -- schema ----------------------------------------------------------------------

def test_schema_version_and_table(env):
    db, sid, _ = env
    assert SCHEMA_VERSION == 12
    assert db.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    cols = {r[1] for r in db.connection.execute("PRAGMA table_info(action_items)")}
    assert {"session_id", "text", "owner", "due_date", "source_timestamp", "done", "manual"} <= cols


def test_migration_from_v11(tmp_path):
    db = Database(str(tmp_path / "m.db"))
    db.connect()
    db.connection.execute("DROP TABLE action_items")
    db.connection.execute("PRAGMA user_version = 11")
    db.connection.commit()
    db.disconnect()
    db = Database(str(tmp_path / "m.db"))
    db.connect()
    assert db.list_action_items() == []
    db.disconnect()


# -- relative dates (session on Monday 2026-12-07) --------------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("next Friday", "2026-12-18"),
    ("Friday", "2026-12-11"),
    ("this Friday", "2026-12-11"),
    ("by tomorrow", "2026-12-08"),
    ("today", "2026-12-07"),
    ("Monday", "2026-12-14"),
    ("next Monday", "2026-12-14"),
    ("in 3 days", "2026-12-10"),
    ("in two weeks", "2026-12-21"),
    ("in 1 month", "2027-01-07"),
    ("end of the week", "2026-12-11"),
    ("next week", "2026-12-14"),
    ("end of the month", "2026-12-31"),
    ("2026-12-25", "2026-12-25"),
    ("whenever", None),
    ("", None),
])
def test_resolve_due_date(phrase, expected):
    assert ai.resolve_due_date(phrase, date(2026, 12, 7)) == expected


def test_month_end_clamps():
    assert ai.resolve_due_date("in 1 month", date(2026, 1, 31)) == "2026-02-28"


# -- parsing ---------------------------------------------------------------------

def test_parse_items_fenced_and_resolves():
    raw = ('```json\n[{"task": "Send the draft", "owner": "Ana", "due": "", "due_text": "next Friday", "at": 5},'
           '{"task": "send the draft"}, {"task": "Book room", "owner": "none", "due": "2026-12-08"}]\n```')
    items = ai.parse_items(raw, START.timestamp(), START.date())
    assert [i["text"] for i in items] == ["Send the draft", "Book room"]
    assert items[0]["due_date"] == "2026-12-18"
    assert items[0]["owner"] == "Ana"
    assert items[0]["source_timestamp"] == int(START.timestamp()) + 5
    assert items[1]["owner"] is None and items[1]["due_date"] == "2026-12-08"


def test_parse_items_object_wrapper_and_garbage():
    assert ai.parse_items('{"action_items": [{"task": "x"}]}', 0, START.date())[0]["text"] == "x"
    assert ai.parse_items("[]", 0, START.date()) == []
    with pytest.raises(ai.ActionItemError):
        ai.parse_items("sorry, no", 0, START.date())


# -- CRUD ------------------------------------------------------------------------

def test_crud(env):
    db, sid, _ = env
    item = db.add_action_item(sid, " Write spec ", owner="Bo", due_date="2026-12-10")
    other = db.add_action_item(sid, "Later", due_date=None)
    rows = db.list_action_items(sid)
    assert [r["text"] for r in rows] == ["Write spec", "Later"]  # dated first
    assert rows[0]["session_name"] == "Sprint planning"
    db.update_action_item(item, done=True, text="Write the spec")
    assert db.list_action_items(sid, include_done=False)[0]["id"] == other
    assert db.list_action_items(owner="bo")[0]["text"] == "Write the spec"
    with pytest.raises(ValueError):
        db.update_action_item(item, text="  ")
    with pytest.raises(ValueError):
        db.add_action_item(sid, "")
    db.delete_action_item(other)
    assert len(db.list_action_items()) == 1


def test_due_filter(env):
    db, sid, _ = env
    db.add_action_item(sid, "A", due_date="2026-12-01")
    db.add_action_item(sid, "B", due_date="2026-12-20")
    assert [r["text"] for r in db.list_action_items(due_before="2026-12-05")] == ["A"]


def test_session_delete_removes_items(env):
    db, sid, _ = env
    db.add_action_item(sid, "A")
    db.delete_session(sid)
    assert db.list_action_items() == []


# -- extraction ------------------------------------------------------------------

def test_extract_stores_and_keeps_manual_and_ticks(env):
    db, sid, _ = env
    prompts = []

    def fake(messages):
        prompts.append(messages[0]["content"])
        return json.dumps([{"task": "Send the draft", "owner": "Ana", "due_text": "next Friday", "at": 5},
                           {"task": "Book the room", "due": "", "due_text": "tomorrow", "at": 40}])

    manual = db.add_action_item(sid, "Mine")
    items = ai.extract_action_items(db, sid, call=fake)
    assert "2026-12-07 (Monday)" in prompts[0] and "[5] Ana, please" in prompts[0]
    assert len(items) == 2
    rows = {r["text"]: r for r in db.list_action_items(sid)}
    assert rows["Send the draft"]["due_date"] == "2026-12-18"
    assert rows["Book the room"]["due_date"] == "2026-12-08"
    assert rows["Mine"]["manual"] == 1
    db.update_action_item(rows["Send the draft"]["id"], done=True)
    ai.extract_action_items(db, sid, call=fake)
    rows = {r["text"]: r for r in db.list_action_items(sid)}
    assert rows["Send the draft"]["done"] == 1 and rows["Mine"]["id"] == manual
    assert len(rows) == 3


def test_extract_errors_are_plain(env):
    db, sid, _ = env
    empty = db.create_session("Empty", START)
    with pytest.raises(ai.ActionItemError, match="Transcribe"):
        ai.extract_action_items(db, empty, call=lambda m: "[]")
    with pytest.raises(ai.ActionItemError):
        ai.extract_action_items(db, sid, call=lambda m: "nope")
    assert db.list_action_items(sid) == []


def test_long_transcript_is_chunked(env):
    db, sid, _ = env
    for i in range(400):
        db.add_transcript(sid, START + timedelta(seconds=100 + i), "word " * 20 + str(i), "mic")
    calls = []
    ai.extract_action_items(db, sid, call=lambda m: calls.append(1) or "[]")
    assert len(calls) > 1


def test_after_summary_hook_never_raises(env, monkeypatch):
    db, sid, _ = env
    monkeypatch.setattr(ai, "load_preference", lambda key, default=None: False)
    ai.extract_after_summary(db, sid)  # off: no AI call
    monkeypatch.setattr(ai, "load_preference", lambda key, default=None: True)

    def boom(messages):
        raise RuntimeError("boom")

    monkeypatch.setattr(ai, "default_call", boom)
    ai.extract_after_summary(db, sid)
    assert db.list_action_items(sid) == []


# -- MCP and export --------------------------------------------------------------

def _mcp_items(path, sid):
    ro = mcp.ReadOnlyDatabase(path)
    ro.connect()
    server = mcp.ChronicleMcpServer(ro, {"enabled": True, "tools": list(mcp.ALL_TOOLS),
                                         "allow_transcripts": True})
    return server._tool_get_action_items({"session": sid})


def test_mcp_reads_table_then_falls_back(env):
    db, sid, path = env
    db.add_summary(sid, "action_items", "- old style", "m")
    assert _mcp_items(path, sid)["action_items"] == ["- old style"]
    db.add_action_item(sid, "New style", owner="Ana", due_date="2026-12-10")
    out = _mcp_items(path, sid)
    assert out["action_items"][0]["task"] == "New style" and out["action_items"][0]["owner"] == "Ana"


def test_export_uses_table(env):
    db, sid, _ = env
    db.add_summary(sid, "action_items", "- old style", "m")
    old = exporter.load_session(db, sid, ("action_items",))
    assert "old style" in old.sections["action_items"]
    db.add_action_item(sid, "Send draft", owner="Ana", due_date="2026-12-10", done=True)
    new = exporter.load_session(db, sid, ("action_items",))
    assert new.sections["action_items"] == "- [x] Send draft (Ana, due 2026-12-10)"


# -- dialog ----------------------------------------------------------------------

class _Window:
    def __init__(self):
        self.prefs = {"speaker_display_name": "Ana"}

    def _get_preference(self, key, default=None):
        return self.prefs.get(key, default)


def test_dialog_tick_delete_find_and_filters(env, qapp, monkeypatch):
    from PySide6.QtCore import Qt
    from src.app.action_items_dialog import ActionItemsDialog

    db, sid, _ = env
    db.add_action_item(sid, "Ana task", owner="Ana", due_date="2026-12-01")
    db.add_action_item(sid, "Bo task", owner="Bo")
    jobs = []

    def run_job(fn, on_done):
        try:
            result, error = fn(), None
        except Exception as e:  # noqa: BLE001
            result, error = None, e
        jobs.append(1)
        on_done(result, error)

    dlg = ActionItemsDialog(db, _Window(), run_job, sid, "Sprint planning")
    assert dlg.table.rowCount() == 2
    dlg.table.item(0, 0).setCheckState(Qt.Checked)
    assert [r["done"] for r in db.list_action_items(sid)].count(1) == 1

    dlg.table.selectRow(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    dlg.delete_selected()
    assert len(db.list_action_items(sid)) == 2
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    dlg.delete_selected()
    assert len(db.list_action_items(sid)) == 1

    monkeypatch.setattr(ai, "default_call", lambda m: json.dumps([{"task": "Found", "owner": "Ana"}]))
    dlg.find_items()
    assert jobs and "Found" in [r["text"] for r in db.list_action_items(sid)]

    cross = ActionItemsDialog(db, _Window(), run_job, None, "")
    cross.show_done.setChecked(True)
    cross.me_check.setChecked(True)
    assert [r["owner"] for r in cross._items] == ["Ana", "Ana"]
    cross.me_check.setChecked(False)
    cross.due_combo.setCurrentIndex(3)  # no due date
    assert all(not r["due_date"] for r in cross._items)
