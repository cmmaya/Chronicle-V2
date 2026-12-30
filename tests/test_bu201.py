"""BU201: pre-meeting briefs."""
from datetime import datetime, timedelta, timezone

import pytest

from src.assistant import brief as briefs
from src.calendar_sync import agenda as model
from src.calendar_sync.events import CalendarEvent
from src.storage.database import Database
from test_bu224 import app, host  # noqa: F401
from test_bu247 import agenda_host, ev  # noqa: F401

UTC = timezone.utc
NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)


def event(title, attendees=(), minutes=10):
    start = NOW + timedelta(minutes=minutes)
    return CalendarEvent(f"id-{title}", "primary", title, start, start + timedelta(hours=1),
                         tuple(attendees))


def add(db, name, days_ago, description="", folder_id=None, status="stopped"):
    sid = db.create_session(name, NOW - timedelta(days=days_ago), status=status)
    db.connection.execute("UPDATE sessions SET description = ?, folder_id = ? WHERE id = ?",
                          (description, folder_id, sid))
    db.connection.commit()
    return sid


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


def test_settings_defaults_and_clamping():
    assert briefs.read_settings({}) == {"enabled": True, "lead_minutes": 5, "sessions": 3}
    assert briefs.read_settings({briefs.PREF_ENABLED: False, briefs.PREF_LEAD: 999,
                                 briefs.PREF_SESSIONS: "x"}) == \
        {"enabled": False, "lead_minutes": 60, "sessions": 3}


def test_title_similarity_ignores_numbers_and_noise():
    assert briefs.similar_titles("Calculus II - Week 3", "Calculus II week 4 lecture")
    assert not briefs.similar_titles("Calculus II", "Physics I")
    assert not briefs.similar_titles("Weekly meeting", "Weekly meeting")  # only noise words


def test_related_sessions_by_people_folder_and_title(db):
    folder = db.create_folder("Work")
    people = add(db, "Kickoff", 20, "Attendees: ana.lopez@uni.edu, Bo")
    in_folder = add(db, "Roadmap chat", 10, folder_id=folder)
    by_title = add(db, "Design review", 3)
    add(db, "Unrelated", 1)
    add(db, "Design review", 0, status="prepared")  # never recorded
    rules = [{"contains": "design", "folder": "Work"}]
    brief = briefs.build_brief(db, event("Design review", ["ana.lopez@uni.edu"]), rules, 3)
    ids = [s.id for s in brief.sessions]
    assert ids == [by_title, in_folder, people]  # newest first
    assert brief.last_session_id == by_title
    reasons = {s.id: s.reasons for s in brief.sessions}
    assert reasons[people] == [briefs.REASON_PEOPLE]
    assert reasons[in_folder] == [briefs.REASON_FOLDER]
    assert briefs.REASON_TITLE in reasons[by_title] and briefs.REASON_FOLDER not in reasons[by_title]
    # The limit keeps the most related one: the same people count most.
    limited = briefs.build_brief(db, event("Design review", ["Ana Lopez"]), rules, 1)
    assert [s.id for s in limited.sessions] == [people]


def test_people_match_email_name_part():
    assert briefs.shared_people(["ana.lopez@uni.edu"], "Attendees: Ana Lopez") == ["ana.lopez@uni.edu"]
    assert briefs.shared_people(["Bo"], "Attendees: Ana") == []


def test_empty_history_gives_no_brief(db):
    add(db, "Physics lab", 2)
    assert briefs.build_brief(db, event("Design review", ["Ana"]), [], 3) is None
    db2_event = event("Physics lab")
    future = add(db, "Physics lab", -3)  # after the event: not "last time"
    brief = briefs.build_brief(db, db2_event, [], 3)
    assert future not in [s.id for s in brief.sessions]


def test_brief_collects_open_items_and_questions(db):
    sid = add(db, "Design review", 7)
    db.add_action_item(sid, "Send mockups", owner="Ana")
    done = db.add_action_item(sid, "Book room")
    db.update_action_item(done, done=1)
    db.add_summary(sid, "full", "1. Overview\nWe met.\n5. Open Questions\n"
                   "- Who owns the budget?\n- None\n6. Decisions\n- Ship it", "test")
    brief = briefs.build_brief(db, event("Design review"), [], 3)
    assert [i["text"] for i in brief.action_items] == ["Send mockups"]
    assert brief.questions == [("Who owns the budget?", "Design review")]
    text = "\n".join(brief.lines())
    assert "Send mockups — Ana" in text and "Who owns the budget?" in text
    assert "Ship it" not in text and "Book room" not in text


def test_open_questions_formats():
    assert briefs.open_questions("## Unclear points\n1. Is the API stable?\n## Next steps\n- x") == \
        ["Is the API stable?"]
    assert briefs.open_questions("Overview\n- nothing here") == []


def test_cache_is_per_event_and_expires(db):
    clock = [0.0]
    cache = briefs.BriefCache(seconds=60, clock=lambda: clock[0])
    e = event("Design review")
    assert cache.get(db, e, [], 3) is None
    add(db, "Design review", 1)
    assert cache.get(db, e, [], 3) is None  # cached
    clock[0] = 61
    assert cache.get(db, e, [], 3) is not None


def test_brief_for_honours_the_setting(db):
    add(db, "Design review", 1)
    briefs.shared_cache()._briefs.clear()
    assert briefs.brief_for(db, event("Design review"), {briefs.PREF_ENABLED: False}) is None
    assert briefs.brief_for(db, event("Design review"), {}) is not None
    assert briefs.brief_for(db, None, {}) is None


# -- start pop-up --------------------------------------------------------------

def _popover(calendar):
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget
    from src.app.start_session_popover import StartSessionPopover
    QApplication.instance() or QApplication([])
    window = QWidget()
    opened = []
    window._open_session_overview = opened.append
    popover = StartSessionPopover(window, QPushButton(window), lambda *a, **k: None,
                                  folders=[], calendar=calendar)
    return window, popover, opened


def test_popover_shows_brief_and_opens_last_session(db):
    sid = add(db, "Design review", 2)
    e = event("Design review", minutes=-1)
    brief = briefs.build_brief(db, e, [], 3)
    window, popover, opened = _popover({"current": e, "next": None, "folder": None,
                                        "autofill": True, "brief": brief})
    assert not popover.brief_box.isHidden()
    assert "Design review" in popover.brief_label.text()
    popover.brief_open_button.click()
    assert opened == [sid]


def test_popover_hides_brief_without_history():
    window, popover, _ = _popover({"current": event("New thing", minutes=-1), "next": None,
                                   "folder": None, "autofill": True, "brief": None})
    assert popover.brief_box.isHidden()


# -- reminder banner -------------------------------------------------------------

def test_banner_uses_lead_time_and_shows_brief(agenda_host, app, monkeypatch):  # noqa: F811
    host, provider, manager = agenda_host
    host.show()
    briefs.shared_cache()._briefs.clear()
    prefs = dict(host._read_preferences())
    prefs[briefs.PREF_LEAD] = 15
    monkeypatch.setattr(host, "_read_preferences", lambda: prefs)
    sid = manager.db.create_session("Design sync", NOW - timedelta(days=7), status="stopped")
    manager.db.add_action_item(sid, "Send mockups")
    provider._events = [ev("soon", NOW + timedelta(minutes=12), title="Design sync")]
    host._refresh_chat_agenda()
    banner = host.calendar_banner
    assert banner.isVisible()
    assert "Last time" in banner.message.text() and "Send mockups" in banner.message.text()
    assert banner.last_button.isVisible()
    banner.last_button.click()
    assert host.session_overview.sid == sid
    assert not banner.isVisible()


def test_banner_without_history_or_when_off(agenda_host, app, monkeypatch):  # noqa: F811
    host, provider, manager = agenda_host
    host.show()
    briefs.shared_cache()._briefs.clear()
    prefs = dict(host._read_preferences())
    prefs[briefs.PREF_ENABLED] = False
    monkeypatch.setattr(host, "_read_preferences", lambda: prefs)
    manager.db.create_session("Design sync", NOW - timedelta(days=7), status="stopped")
    provider._events = [ev("late", NOW + timedelta(minutes=12), title="Design sync")]
    host._refresh_chat_agenda()
    assert not host.calendar_banner.isVisible()  # off → back to the five-minute reminder
    provider._events = [ev("soon", NOW + timedelta(minutes=4), title="Other thing")]
    host._refresh_chat_agenda()
    assert host.calendar_banner.isVisible()
    assert "Last time" not in host.calendar_banner.message.text()
    assert not host.calendar_banner.last_button.isVisible()
