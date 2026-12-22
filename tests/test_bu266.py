"""Folder suggestions and meeting-summary preparation."""

from datetime import datetime, timedelta, timezone

from src.app.workspace.folder_suggest import suggest_folder


START = datetime(2026, 12, 21, 15, tzinfo=timezone.utc)
FOLDERS = [{"id": 1, "name": "Algorithms"}, {"id": 2, "name": "Team"}]


def prior(folder_id, name, **metadata):
    return {
        "name": name,
        "folder_id": folder_id,
        "start_time": (START - timedelta(weeks=1)).timestamp(),
        **metadata,
    }


def test_title_matches_folder_and_numbered_history():
    assert suggest_folder("Algorithms · Lecture 12", START, FOLDERS, []) == 1
    history = [prior(2, "Weekly sync 9")]
    assert suggest_folder("Weekly Sync 10", START, FOLDERS, history) == 2


def test_series_outweighs_title_and_weak_clues_do_not_suggest():
    history = [prior(2, "Previous title", source="work", series="weekly")]
    assert suggest_folder("New title", START, FOLDERS, history, source="work") is None
    assert suggest_folder("Algorithms", START, FOLDERS, history, series="weekly") == 2


def test_ties_and_prepared_history_do_not_suggest():
    history = [prior(1, "Review"), prior(2, "Review")]
    assert suggest_folder("Review", START, FOLDERS, history) is None
    history[0]["status"] = "prepared"
    assert suggest_folder("Review", START, FOLDERS, history) == 2
