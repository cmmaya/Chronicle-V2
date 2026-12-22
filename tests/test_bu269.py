"""BU269: one preferences module with safe, atomic writes."""
import json
import threading

import pytest

from src import paths, preferences


@pytest.fixture
def prefs_file(tmp_path, monkeypatch):
    target = tmp_path / "preferences.json"
    monkeypatch.setattr(paths, "preferences_path", lambda: target)
    return target


def test_missing_file_gives_defaults(prefs_file):
    assert preferences.read() == {}
    assert preferences.get("x", 5) == 5


def test_none_removes_a_key(prefs_file):
    preferences.update(a=1, b=2)
    preferences.update(a=None)
    assert json.loads(prefs_file.read_text()) == {"b": 2}


def test_two_threads_keep_both_keys(prefs_file):
    def worker(name):
        for i in range(200):
            preferences.update(**{name: i})
    threads = [threading.Thread(target=worker, args=(n,)) for n in ("left", "right")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert preferences.read() == {"left": 199, "right": 199}


def test_unreadable_file_is_never_overwritten(prefs_file):
    prefs_file.write_text('{"truncated": ')
    with pytest.raises(preferences.PreferencesError):
        preferences.update(theme="dark")
    assert prefs_file.read_text() == '{"truncated": '
    backups = list(prefs_file.parent.glob("preferences.json.bad-*"))
    assert len(backups) == 1 and backups[0].read_text() == '{"truncated": '


def test_session_manager_store_keeps_unreadable_file(prefs_file):
    from src.app.session_manager import SessionManager
    prefs_file.write_text("[1, 2]")
    SessionManager._store_preference("k", 1)  # logs, does not raise
    assert prefs_file.read_text() == "[1, 2]"


def test_replace_all_writes_whole_dict(prefs_file):
    preferences.update(a=1)
    preferences.replace_all({"b": 2})
    assert preferences.read() == {"b": 2}
    assert [p.name for p in prefs_file.parent.iterdir()] == ["preferences.json"]
