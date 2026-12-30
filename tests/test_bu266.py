"""Folder suggestions and meeting-summary preparation."""

from datetime import datetime, timedelta, timezone

from src.app.workspace.folder_suggest import suggest_folder
from test_bu224 import app, host  # noqa: F401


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


def test_recap_reads_latest_eligible_folder_meetings(tmp_path, monkeypatch):
    import json

    from src.storage.database import Database
    from src.summarization import last_meetings

    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    try:
        folder = db.create_folder("Team")
        current = db.create_session("Weekly sync", START, status="prepared")
        db.set_session_folder(current, folder)
        previous = []
        for days in range(1, 6):
            when = START - timedelta(days=days)
            session_id = db.create_session(f"Earlier meeting {days}", when, status="completed")
            db.set_session_folder(session_id, folder)
            if days != 1:
                db.add_transcript(session_id, when, f"Transcript {days}", "mic")
                previous.append(session_id)
        db.add_summary(previous[0], "full", "Saved summary", "fake")
        meetings = last_meetings.earlier_meetings(db, db.get_session(current))
        assert [meeting["id"] for meeting in meetings] == previous[:3]
        assert [meeting["source"] for meeting in meetings] == [
            "Saved summary", "Transcript 3", "Transcript 4",
        ]

        def complete(messages):
            supplied = json.loads(messages[1]["content"])
            return json.dumps([
                {"id": item["id"], "bullets": ["Decision", "Open item", "Next step"]}
                for item in reversed(supplied)
            ])

        monkeypatch.setattr(last_meetings.llm, "complete", complete)
        recap = last_meetings.generate_recap(meetings)
        assert [section["session_id"] for section in recap] == previous[:3]
        assert all(len(section["bullets"]) == 3 for section in recap)
    finally:
        db.disconnect()


def test_prepare_folder_and_safe_undo(tmp_path):
    from src.app.workspace.calendar_session import CalendarOccurrence, prepare_occurrence
    from src.storage.database import Database

    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    try:
        suggested = db.create_folder("Suggested")
        chosen = db.create_folder("Chosen")
        event = CalendarOccurrence("google", "owner", "event-123", "Weekly sync")
        session_id, moved = prepare_occurrence(db, event, suggested)
        assert moved and db.get_session(session_id)["folder_id"] == suggested
        assert prepare_occurrence(db, event, chosen) == (session_id, False)
        assert db.undo_suggested_folder(session_id, suggested)
        assert db.get_session(session_id)["folder_id"] is None
        assert prepare_occurrence(db, event, suggested) == (session_id, True)
        db.set_session_folder(session_id, chosen)
        assert not db.undo_suggested_folder(session_id, suggested)
        assert db.get_session(session_id)["folder_id"] == chosen
    finally:
        db.disconnect()


def test_reminder_suggests_then_files_and_undoes():
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication
    from src.app.workspace.agenda import ReminderBanner
    from src.calendar_sync.agenda import AgendaItem
    from src.calendar_sync.events import CalendarEvent
    from src.storage.database import Database

    app = QApplication.instance() or QApplication([])
    db = Database(":memory:")
    db.connect()
    folder = db.create_folder("Algorithms")
    opened = []
    host = SimpleNamespace(session_manager=SimpleNamespace(db=db),
                           _read_preferences=lambda: {}, _open_session_overview=opened.append)
    banner = ReminderBanner(host)
    event = CalendarEvent("lectures_20261221T150000Z", "class", "Algorithms · Lecture 12",
                          START, START + timedelta(hours=1))
    item = AgendaItem(event, "google", "student", "upcoming")
    try:
        banner.show_items([item], START - timedelta(minutes=5))
        assert "Folder: Algorithms (suggested)" in banner.message.text()
        assert db.get_calendar_session("google", "student", item.occurrence_id) is None
        banner.open_button.click()
        assert db.get_session(opened[-1])["folder_id"] == folder
        assert "Moved to Algorithms" == banner.message.text()
        banner.undo_button.click()
        assert db.get_session(opened[-1])["folder_id"] is None
    finally:
        banner.close()
        db.disconnect()
        app.processEvents()


def test_reminder_respects_folder_suggestion_setting():
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication
    from src.app.workspace.agenda import ReminderBanner
    from src.calendar_sync.agenda import PREF_SUGGEST_FOLDER, AgendaItem
    from src.calendar_sync.events import CalendarEvent
    from src.storage.database import Database

    assert PREF_SUGGEST_FOLDER == "suggest_calendar_folder"  # stored key must not change
    app = QApplication.instance() or QApplication([])
    db = Database(":memory:")
    db.connect()
    db.create_folder("Algorithms")
    host = SimpleNamespace(session_manager=SimpleNamespace(db=db),
                           _read_preferences=lambda: {PREF_SUGGEST_FOLDER: False},
                           _open_session_overview=lambda _sid: None)
    banner = ReminderBanner(host)
    event = CalendarEvent("lectures_20261221T150000Z", "class", "Algorithms · Lecture 12",
                          START, START + timedelta(hours=1))
    try:
        banner.show_items([AgendaItem(event, "google", "student", "upcoming")],
                          START - timedelta(minutes=5))
        assert banner.suggestion is None
        assert "Folder:" not in banner.message.text()
    finally:
        banner.close()
        db.disconnect()
        app.processEvents()


def test_settings_checkbox_for_folder_suggestion(host):
    from src.app import settings_dialog as sd
    from src.calendar_sync.agenda import PREF_SUGGEST_FOLDER

    dialog = sd.SettingsDialog(host)
    try:
        dialog.select_page('Calendar')
        check = dialog.calendar_suggest_folder_check
        assert check.isChecked()
        assert check.toolTip()
        check.setChecked(False)
        assert dialog.draft._get_preference(PREF_SUGGEST_FOLDER) is False
        check.setChecked(True)
        assert dialog.draft._get_preference(PREF_SUGGEST_FOLDER) is True
    finally:
        dialog.close()
