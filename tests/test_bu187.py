import io
import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from src.mcp_server import server as mcp
from src.storage.database import Database

START = datetime(2026, 3, 3, 10, 0, 0)


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "chronicle.db"
    db = Database(str(path))
    db.connect()
    sid = db.create_session("Auth flow planning", START)
    for i in range(300):
        db.add_transcript(sid, START + timedelta(seconds=i), f"line {i} about oauth tokens", "mic")
    db.add_summary(sid, "full", "We decided to use OAuth device flow. " * 3, "m")
    db.add_summary(sid, "action_items", "- Alice: write the spec", "m")
    sid2 = db.create_session("Lecture on graphs", START + timedelta(days=40))
    db.add_summary(sid2, "full", "Graph traversal basics", "m")
    db.disconnect()
    return str(path)


def make(db_path, **over):
    settings = {"enabled": True, "tools": list(mcp.ALL_TOOLS), "allow_transcripts": True}
    settings.update(over)
    db = mcp.ReadOnlyDatabase(db_path)
    db.connect()
    return mcp.ChronicleMcpServer(db, settings), db


def raw(server, name, **args):
    resp = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": name, "arguments": args}})
    result = resp["result"]
    return result["isError"], result["content"][0]["text"]


def call(server, name, **args):
    err, text = raw(server, name, **args)
    return err, (text if err else json.loads(text))


def tool_names(server):
    return [t["name"] for t in server.handle({"id": 1, "method": "tools/list"})["result"]["tools"]]


def test_database_is_read_only(db_path):
    db = mcp.ReadOnlyDatabase(db_path)
    db.connect()
    with pytest.raises(sqlite3.OperationalError):
        db.connection.execute("INSERT INTO sessions (name, start_time, status) VALUES ('x', 1, 'a')")
    with pytest.raises(sqlite3.OperationalError):
        db.connection.execute("DELETE FROM sessions")
    assert len(db.list_sessions()) == 2
    db.disconnect()


def test_missing_database_is_not_created(tmp_path):
    missing = tmp_path / "nope.db"
    with pytest.raises(FileNotFoundError):
        mcp.ReadOnlyDatabase(str(missing))
    assert mcp.run(db_path=str(missing)) == 1
    assert not missing.exists()


def test_reads_while_app_writes(db_path):
    app = Database(db_path)
    app.connect()
    server, db = make(db_path)
    app.create_session("Written later", START + timedelta(days=90))
    err, data = call(server, "list_sessions")
    assert not err and len(data["sessions"]) == 3
    app.disconnect()
    db.disconnect()


def test_off_by_default_lists_no_tools(db_path, tmp_path):
    settings = mcp.load_settings(tmp_path / "missing.json")
    assert settings["enabled"] is False
    server, _ = make(db_path, **settings)
    assert tool_names(server) == []
    init = server.handle({"id": 2, "method": "initialize", "params": {}})["result"]
    assert "turned off" in init["instructions"]
    err, text = raw(server, "list_sessions")
    assert err and "turned off" in text


def test_load_settings_from_preferences(tmp_path):
    p = tmp_path / "preferences.json"
    p.write_text(json.dumps({"mcp_enabled": True, "mcp_tools": ["get_summary", "bogus"]}))
    assert mcp.load_settings(p) == {"enabled": True, "tools": ["get_summary"],
                                    "allow_transcripts": False}
    p.write_text("{broken")
    assert mcp.load_settings(p)["enabled"] is False


def test_disabled_tools_are_not_listed_or_callable(db_path):
    server, _ = make(db_path, tools=["list_sessions", "get_summary"])
    assert tool_names(server) == ["list_sessions", "get_summary"]
    err, text = raw(server, "get_transcript", session=1)
    assert err and "not available" in text


def test_transcript_permission(db_path):
    server, _ = make(db_path, allow_transcripts=False)
    assert "get_transcript" not in tool_names(server)
    err, data = call(server, "ask_session", session=1, question="oauth")
    assert not err and "transcript_passages" not in data and data["summaries"]
    err, data = call(server, "search_sessions", query="oauth")
    assert data["sessions"] and all("matched_transcript" not in s for s in data["sessions"])


def test_no_write_tools():
    assert not [n for n in mcp.ALL_TOOLS
                if n.split("_")[0] in ("create", "add", "delete", "update", "start", "set")]


def test_tools_return_expected_data(db_path):
    server, _ = make(db_path)
    err, data = call(server, "search_sessions", query="graph")
    assert [s["name"] for s in data["sessions"]] == ["Lecture on graphs"]
    err, data = call(server, "list_sessions", since="2026-04-01")
    assert [s["name"] for s in data["sessions"]] == ["Lecture on graphs"]
    err, data = call(server, "get_summary", session="auth")
    assert data["session"]["id"] == 1 and data["summaries"][0]["type"] == "full"
    err, data = call(server, "get_action_items", session=1)
    assert "Alice" in data["action_items"][0]
    err, data = call(server, "get_action_items", session=2)
    assert data["action_items"] == []
    err, data = call(server, "list_screenshots", session=1)
    assert data["total"] == 0
    err, data = call(server, "ask_session", session=1, question="What did we decide about oauth?")
    assert not err and data["summaries"]


def test_results_are_bounded(db_path):
    server, _ = make(db_path)
    err, data = call(server, "get_transcript", session=1)
    assert len(data["lines"]) == mcp.MAX_TRANSCRIPT_LINES and data["total_lines_in_range"] == 300
    assert "note" in data
    err, data = call(server, "get_transcript", session=1, **{"from": 10, "to": 19})
    assert [x["offset_seconds"] for x in data["lines"]] == list(range(10, 20))
    err, data = call(server, "search_sessions", query="oauth", limit=9999)
    assert len(data["sessions"]) <= mcp.MAX_ITEMS
    assert len(mcp._cap("x" * 100000)) < mcp.MAX_RESULT_CHARS + 100
    _, text = raw(server, "get_transcript", session=1)
    assert len(text) < mcp.MAX_RESULT_CHARS + 100


def test_plain_errors(db_path):
    server, _ = make(db_path)
    err, text = raw(server, "get_summary", session="zzz nothing")
    assert err and "list_sessions" in text and "Traceback" not in text
    assert raw(server, "search_sessions", query="  ")[0]
    err, text = raw(server, "list_sessions", since="garbage")
    assert err and "date" in text
    assert raw(server, "get_transcript", session=1, **{"from": "x"})[0]


def test_stdio_loop(db_path):
    server, _ = make(db_path)
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "nope"},
    ]
    stdin = io.StringIO("\n".join(json.dumps(m) for m in lines) + "\nnot json\n")
    stdout = io.StringIO()
    mcp.serve(server, stdin, stdout)
    out = [json.loads(x) for x in stdout.getvalue().splitlines()]
    assert [o["id"] for o in out] == [1, 2, 3, None]  # no reply to the notification
    assert out[0]["result"]["serverInfo"]["name"] == "chronicle"
    assert len(out[1]["result"]["tools"]) == len(mcp.ALL_TOOLS)
    assert out[2]["error"]["code"] == -32601 and out[3]["error"]["code"] == -32700


def test_main_mcp_flag_does_not_start_ui(monkeypatch):
    from src import main as app_main
    called = {}
    monkeypatch.setattr(mcp, "run", lambda: called.setdefault("ran", 0))
    monkeypatch.setattr(app_main, "setup_logging",
                        lambda *a: pytest.fail("UI path taken"))
    assert app_main.main(["--mcp"]) == 0 and "ran" in called
