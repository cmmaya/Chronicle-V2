"""BU200: read the calendar to name and file new sessions."""
from datetime import datetime, timedelta, timezone

import pytest

from src.calendar_sync import events as ev
from src.calendar_sync import google_auth

UTC = timezone.utc
NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)


def make(title, start_min, length_min=60, cal="primary", attendees=()):
    start = NOW + timedelta(minutes=start_min)
    return ev.CalendarEvent(f"id-{title}", cal, title, start,
                            start + timedelta(minutes=length_min), tuple(attendees))


# -- matching by time -------------------------------------------------------

def test_current_event_is_the_running_one():
    events = [make("Earlier", -120), make("Lecture", -30), make("Later", 90)]
    assert ev.current_event(events, NOW).title == "Lecture"


def test_starting_a_few_minutes_early_belongs_to_the_event():
    assert ev.current_event([make("Standup", 5)], NOW).title == "Standup"
    assert ev.current_event([make("Standup", 15)], NOW) is None


def test_overlapping_events_pick_the_latest_started():
    events = [make("All afternoon", -60, 240), make("Design review", -10)]
    assert ev.current_event(events, NOW).title == "Design review"


def test_ended_event_is_not_current():
    assert ev.current_event([make("Done", -90, 60)], NOW) is None


def test_next_event_within_the_hour():
    events = [make("Now", -10), make("Design review", 30), make("Tomorrow", 60 * 20)]
    assert ev.next_event(events, NOW).title == "Design review"
    assert ev.next_event([make("Tomorrow", 60 * 20)], NOW) is None


# -- folder rules -----------------------------------------------------------

def test_parse_and_format_rules():
    rules = ev.parse_rules("Calculus -> Calculus II\nnonsense\n -> x\nDesign -> Work")
    assert rules == [{"contains": "Calculus", "folder": "Calculus II"},
                     {"contains": "Design", "folder": "Work"}]
    assert ev.parse_rules(ev.format_rules(rules)) == rules


def test_folder_for_is_case_insensitive_and_first_rule_wins():
    rules = ev.parse_rules("calculus -> Calculus II\nlecture -> Lectures")
    assert ev.folder_for("CALCULUS lecture 4", rules) == "Calculus II"
    assert ev.folder_for("Physics lecture", rules) == "Lectures"
    assert ev.folder_for("Lunch", rules) is None


def test_settings_defaults_for_a_first_time_user():
    settings = ev.read_settings({})
    assert settings == {"read": True, "calendars": ["primary"], "autofill": True, "rules": []}


# -- API parsing ------------------------------------------------------------

def test_parse_event_keeps_attendees_and_skips_self_and_rooms():
    item = {"id": "a", "summary": "Design review",
            "start": {"dateTime": "2026-12-14T15:00:00Z"},
            "end": {"dateTime": "2026-12-14T16:00:00+00:00"},
            "attendees": [{"email": "me@x", "self": True},
                          {"email": "ana@x", "displayName": "Ana"},
                          {"email": "room@x", "resource": True},
                          {"email": "bo@x"}]}
    event = ev.parse_event(item, "primary")
    assert event.title == "Design review"
    assert event.attendees == ("Ana", "bo@x")
    assert event.start == NOW


def test_parse_event_skips_all_day_cancelled_and_declined():
    assert ev.parse_event({"id": "a", "start": {"date": "2026-12-14"},
                           "end": {"date": "2026-12-15"}}, "primary") is None
    timed = {"id": "b", "start": {"dateTime": "2026-12-14T15:00:00Z"},
             "end": {"dateTime": "2026-12-14T16:00:00Z"}}
    assert ev.parse_event({**timed, "status": "cancelled"}, "primary") is None
    declined = {**timed, "attendees": [{"self": True, "responseStatus": "declined"}]}
    assert ev.parse_event(declined, "primary") is None
    assert ev.parse_event(timed, "primary").title == "Untitled event"


# -- cache: offline and non-blocking -----------------------------------------

def test_cache_survives_restart_and_offline(tmp_path):
    path = tmp_path / "cache.json"
    cache = ev.EventCache(fetch=lambda ids: [make("Lecture", -5)], path=path)
    assert cache.events(["primary"]) == []
    assert cache.refresh(["primary"])
    cache.wait()
    assert [e.title for e in cache.events(["primary"])] == ["Lecture"]

    def offline(_ids):
        raise ev.CalendarError("Could not reach Google Calendar.")
    restarted = ev.EventCache(fetch=offline, path=path)
    restarted.refresh(["primary"])
    restarted.wait()
    assert [e.title for e in restarted.events(["primary"])] == ["Lecture"]
    assert restarted.last_error.startswith("Could not reach")


def test_cache_does_not_refetch_within_interval_and_filters_calendars(tmp_path):
    calls = []

    def fetch(ids):
        calls.append(ids)
        return [make("Work", 0, cal="work"), make("Home", 0)]
    cache = ev.EventCache(fetch=fetch, path=tmp_path / "c.json")
    cache.refresh(["primary", "work"])
    cache.wait()
    assert not cache.refresh(["primary", "work"])
    assert len(calls) == 1
    assert [e.title for e in cache.events(["work"])] == ["Work"]
    cache.clear()
    assert cache.events(["work"]) == []


def test_suggestion_needs_read_access(monkeypatch, tmp_path):
    cache = ev.EventCache(fetch=lambda ids: [], path=tmp_path / "c.json")
    monkeypatch.setattr(google_auth, "connection_state", lambda: (True, "a@x", "chronicle"))
    monkeypatch.setattr(google_auth, "can_read_events", lambda: False)
    assert ev.session_suggestion({}, NOW, cache)["current"] is None


def test_suggestion_prefills_current_event_and_folder(monkeypatch, tmp_path):
    cache = ev.EventCache(fetch=lambda ids: [make("Calculus lecture", -5), make("Lab", 40)],
                          path=tmp_path / "c.json")
    cache.refresh(["primary"])
    cache.wait()
    monkeypatch.setattr(google_auth, "connection_state", lambda: (True, "a@x", "chronicle"))
    monkeypatch.setattr(google_auth, "can_read_events", lambda: True)
    prefs = {ev.PREF_RULES: [{"contains": "calculus", "folder": "Calculus II"}]}
    suggestion = ev.session_suggestion(prefs, NOW, cache)
    assert suggestion["current"].title == "Calculus lecture"
    assert suggestion["next"].title == "Lab"
    assert suggestion["folder"] == "Calculus II"
    assert ev.session_suggestion({ev.PREF_READ: False}, NOW, cache)["current"] is None


def test_can_read_events_needs_recorded_scope(monkeypatch):
    monkeypatch.setattr(google_auth, "_read_prefs", lambda: {})
    assert not google_auth.can_read_events()
    monkeypatch.setattr(google_auth, "_read_prefs",
                        lambda: {google_auth.PREF_SCOPES: [google_auth.READ_SCOPE]})
    assert google_auth.can_read_events()
    assert google_auth.READ_SCOPE in google_auth.SCOPES


# -- start pop-up ------------------------------------------------------------

@pytest.fixture
def popover_factory():
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget
    from src.app.start_session_popover import StartSessionPopover

    QApplication.instance() or QApplication([])
    keep = []

    def build(calendar, **kwargs):
        window = QWidget()
        window.resize(900, 700)
        keep.append(window)
        anchor = QPushButton(window)
        popover = StartSessionPopover(
            window, anchor, lambda *a, **k: None,
            folders=[(1, "📚 Calculus II"), (2, "💼 Work")], calendar=calendar, **kwargs)
        return popover
    return build


def test_popover_prefills_name_folder_and_attendees(popover_factory):
    current = make("Calculus lecture", -5, attendees=("Ana", "Bo"))
    popover = popover_factory({"current": current, "next": None,
                               "folder": "Calculus II", "autofill": True})
    assert popover.name_input.text() == "Calculus lecture"
    assert popover.selected_folder_id() == 1
    assert "with Ana, Bo" in popover.calendar_label.text()
    assert popover.up_next_row.isHidden()


def test_popover_up_next_start_uses_that_event(popover_factory):
    upcoming = make("Design review", 30)
    popover = popover_factory({"current": None, "next": upcoming,
                               "folder": None, "autofill": True})
    assert "Up next: Design review at" in popover.up_next_label.text()
    started = []
    popover.start_requested.connect(lambda name, *_: started.append(name))
    popover.up_next_button.click()
    assert started == ["Design review"]


def test_popover_without_calendar_or_autofill_keeps_defaults(popover_factory):
    plain = popover_factory({})
    assert plain.calendar_label.isHidden() and plain.up_next_row.isHidden()
    off = popover_factory({"current": make("X", -5), "next": None,
                           "folder": None, "autofill": False})
    assert off.name_input.text() != "X"
