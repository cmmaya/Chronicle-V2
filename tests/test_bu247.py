"""Connected agenda and five-minute reminder (BU247)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from src.calendar_sync import agenda as model
from src.calendar_sync import events as calendar_events
from src.calendar_sync.events import CalendarEvent, EventCache, parse_event
from test_bu224 import app, host  # noqa: F401
from test_bu246 import make_manager

BOGOTA = ZoneInfo('America/Bogota')
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=BOGOTA)


def ev(eid, start, minutes=60, title=None, cal='primary'):
    return CalendarEvent(eid, cal, title or eid, start, start + timedelta(minutes=minutes))


class FakeProvider:
    name = 'google'
    label = 'Google Calendar'

    def __init__(self, events=(), state=model.STATE_CONNECTED, error=None):
        self._events = list(events)
        self._state = state
        self._error = error
        self.refreshes = 0

    def state(self):
        return self._state

    def account(self):
        return 'me@example.com'

    def events(self):
        return list(self._events)

    def refresh(self):
        self.refreshes += 1

    def last_error(self):
        return self._error


# ------------------------------------------------------------------ model

def test_today_includes_earlier_events_and_states():
    events = [ev('early', NOW - timedelta(hours=3)), ev('now', NOW - timedelta(minutes=10)),
              ev('later', NOW + timedelta(hours=2)), ev('tomorrow', NOW + timedelta(days=1))]
    agenda = model.build_agenda([FakeProvider(events)], NOW)
    assert [d.label for d in agenda.days] == ['Today']
    assert [(i.event.id, i.state) for i in agenda.days[0].items] == [
        ('early', model.PAST), ('now', model.NOW), ('later', model.UPCOMING)]


def test_next_seven_days_expands_with_labels():
    events = [ev('tomorrow', NOW + timedelta(days=1)), ev('day6', NOW + timedelta(days=6)),
              ev('day7', NOW + timedelta(days=7))]
    agenda = model.build_agenda([FakeProvider(events)], NOW, days=7)
    assert len(agenda.days) == 7
    assert agenda.days[1].label == 'Tomorrow'
    assert [i.event.id for d in agenda.days for i in d.items] == ['tomorrow', 'day6']


def test_day_boundaries_follow_local_zone():
    # 04:30 UTC on the 15th is 23:30 on the 14th in Bogotá: still today.
    late = ev('late', datetime(2026, 12, 15, 4, 30, tzinfo=timezone.utc))
    # 05:30 UTC on the 15th is 00:30 on the 15th in Bogotá: tomorrow.
    after = ev('after', datetime(2026, 12, 15, 5, 30, tzinfo=timezone.utc))
    # Started yesterday evening, still running this morning.
    overnight = ev('overnight', NOW - timedelta(hours=12), minutes=13 * 60)
    days = model.build_days([(e, 'google', 'a') for e in (late, after, overnight)], NOW, 2)
    assert [i.event.id for i in days[0].items] == ['overnight', 'late']
    assert [i.event.id for i in days[1].items] == ['after']
    # The same events seen from Tokyo fall on different days.
    tokyo = NOW.astimezone(ZoneInfo('Asia/Tokyo'))
    days = model.build_days([(late, 'google', 'a')], tokyo, 2)
    assert days[0].day == tokyo.date() and [i.event.id for i in days[0].items] == ['late']


def test_canceled_titles_and_duplicates_are_skipped():
    events = [ev('a', NOW + timedelta(hours=1), title='Canceled: Standup'),
              ev('b', NOW + timedelta(hours=1), title='cancelled: Review'),
              ev('c', NOW + timedelta(hours=2), title='Planning'),
              ev('c', NOW + timedelta(hours=2), title='Planning')]
    agenda = model.build_agenda([FakeProvider(events)], NOW)
    assert [i.event.title for i in agenda.days[0].items] == ['Planning']
    item = {'id': 'x', 'summary': 'Canceled: Sync', 'start': {'dateTime': '2026-12-14T10:00:00Z'},
            'end': {'dateTime': '2026-12-14T11:00:00Z'}}
    assert parse_event(item, 'primary') is None


def test_disconnected_off_empty_and_offline_states():
    assert model.build_agenda([FakeProvider(state=model.STATE_DISCONNECTED)], NOW).state == 'disconnected'
    off = model.build_agenda([FakeProvider(state=model.STATE_OFF)], NOW)
    assert off.state == 'off' and off.days == []
    provider = FakeProvider()
    empty = model.build_agenda([provider], NOW)
    assert empty.state == 'connected' and empty.empty and provider.refreshes == 1
    offline = model.build_agenda([FakeProvider([ev('x', NOW)], error='No internet')], NOW,
                                 refresh=False)
    assert offline.error == 'No internet' and not offline.empty


def test_reminder_fires_once_and_again_when_moved():
    tracker = model.ReminderTracker()
    soon = ev('s', NOW + timedelta(minutes=4))
    far = ev('f', NOW + timedelta(minutes=20))
    agenda = model.build_agenda([FakeProvider([soon, far])], NOW)
    assert [i.event.id for i in tracker.due(agenda, NOW)] == ['s']
    # A refresh rebuilds the agenda: no second banner.
    agenda = model.build_agenda([FakeProvider([soon, far])], NOW)
    assert tracker.due(agenda, NOW + timedelta(minutes=1)) == []
    # Running events never trigger; a moved event reminds again.
    moved = ev('s', NOW + timedelta(minutes=3))
    agenda = model.build_agenda([FakeProvider([moved, ev('r', NOW - timedelta(minutes=1))])], NOW)
    assert [i.event.id for i in tracker.due(agenda, NOW)] == ['s']
    assert [i.event.id for i in tracker.due(
        model.build_agenda([FakeProvider([far])], NOW), NOW + timedelta(minutes=15))] == ['f']


def test_cache_offline_keeps_saved_events_and_agenda_fetch_window(tmp_path, monkeypatch):
    path = tmp_path / 'cache.json'
    cache = EventCache(fetch=lambda ids: [ev('saved', NOW)], path=path)
    cache.refresh(['primary']); cache.wait()

    def offline(ids):
        raise calendar_events.CalendarError('Could not reach Google Calendar.')
    again = EventCache(fetch=offline, path=path)
    again.refresh(['primary']); again.wait()
    assert [e.id for e in again.events(['primary'])] == ['saved']
    assert again.last_error == 'Could not reach Google Calendar.'

    seen = {}
    monkeypatch.setattr(calendar_events, 'list_events',
                        lambda ids, now, lookahead, max_results: seen.update(now=now, ahead=lookahead) or [])
    calendar_events.list_agenda_events(['primary'], now=NOW)
    assert seen['now'] == datetime(2026, 12, 14, 0, 0, tzinfo=BOGOTA)
    assert seen['ahead'] == timedelta(days=8)


# ------------------------------------------------------------------ widgets

@pytest.fixture
def agenda_host(host, tmp_path, monkeypatch):  # noqa: F811
    fixture_manager = host.session_manager
    manager = make_manager(tmp_path, read_preferences=host._read_preferences)
    host.session_manager = manager
    host.live_transcription_action.setChecked(False)
    provider = FakeProvider()
    monkeypatch.setattr(host, '_agenda_providers', lambda: [provider])
    monkeypatch.setattr(host, '_agenda_now', lambda: NOW)
    host._reminders = model.ReminderTracker()
    host.chat_agenda.expanded = False
    host.calendar_banner.hide()
    yield host, provider, manager
    if manager.get_active_session() is not None:
        manager.stop_session(auto_transcribe=False, finalize=False)
    host._show_workspace('chat')
    if getattr(host, 'session_overview', None) is not None:
        host.workspace_stack.removeWidget(host.session_overview)
        host.session_overview.deleteLater()
        host.session_overview = None
    host.session_manager = fixture_manager
    manager.close()


def test_agenda_rows_actions_and_already_recording(agenda_host, app):  # noqa: F811
    host, provider, manager = agenda_host
    provider._events = [ev('past', NOW - timedelta(hours=2), title='Lecture'),
                        ev('now', NOW - timedelta(minutes=5), title='Standup'),
                        ev('next', NOW + timedelta(hours=3), title='Review')]
    host._refresh_chat_agenda()
    rows = {r.item.event.id: r for r in host.chat_agenda.row_widgets()}
    assert set(rows) == {'past', 'now', 'next'}
    assert rows['next'].prepare_button.text() == 'Prepare'
    assert rows['next'].start_button.isHidden()
    assert not rows['now'].start_button.isHidden()

    rows['now'].start_button.click()
    sid = manager.get_active_session().id
    assert manager.get_active_session().name == 'Standup'
    host._refresh_chat_agenda(fetch=False)
    rows = {r.item.event.id: r for r in host.chat_agenda.row_widgets()}
    assert rows['now'].prepare_button.text() == 'Open overview'
    assert rows['now'].start_button.isHidden()

    # Another running event while recording: "Already recording", no Start.
    provider._events.append(ev('overlap', NOW - timedelta(minutes=1), title='Overlap'))
    host._refresh_chat_agenda(fetch=False)
    overlap = [r for r in host.chat_agenda.row_widgets() if r.item.event.id == 'overlap'][0]
    assert overlap.start_button.isHidden() and not overlap.recording_label.isHidden()

    manager.stop_session(auto_transcribe=False, finalize=False)
    host._refresh_chat_agenda(fetch=False)
    rows = {r.item.event.id: r for r in host.chat_agenda.row_widgets()}
    rows['now'].prepare_button.click()
    assert host.session_overview.sid == sid
    rows['next'].prepare_button.click()
    assert manager.db.get_calendar_session('google', 'me@example.com', 'primary:next') is not None


def test_toggle_and_status_messages(agenda_host, app):  # noqa: F811
    host, provider, _ = agenda_host
    host._refresh_chat_agenda()
    assert host.chat_agenda.status_label.text() == 'Nothing on your calendar today.'
    provider._events = [ev('later', NOW + timedelta(days=3), title='Trip')]
    host.chat_agenda.toggle_button.click()
    assert host.chat_agenda.toggle_button.text() == 'Show today only'
    assert [r.item.event.id for r in host.chat_agenda.row_widgets()] == ['later']
    host.chat_agenda.toggle_button.click()
    assert host.chat_agenda.row_widgets() == []
    provider._state = model.STATE_DISCONNECTED
    host._refresh_chat_agenda()
    assert 'Settings → Calendar' in host.chat_agenda.status_label.text()
    assert host.chat_agenda.toggle_button.isHidden()


def test_banner_shows_once_and_dismisses(agenda_host, app):  # noqa: F811
    host, provider, manager = agenda_host
    host.show()
    provider._events = [ev('soon', NOW + timedelta(minutes=5), title='Design sync')]
    host._refresh_chat_agenda()
    assert host.calendar_banner.isVisible()
    assert 'Design sync' in host.calendar_banner.message.text()
    assert 'in 5 min' in host.calendar_banner.message.text()
    host.calendar_banner.dismiss_button.click()
    assert not host.calendar_banner.isVisible()
    host._refresh_chat_agenda()
    assert not host.calendar_banner.isVisible()
    # The banner's Prepare opens the linked overview.
    provider._events.append(ev('soon2', NOW + timedelta(minutes=2), title='Retro'))
    host._refresh_chat_agenda()
    host.calendar_banner.open_button.click()
    assert host.session_overview.sid == manager.db.get_calendar_session(
        'google', 'me@example.com', 'primary:soon2')['id']
    assert not host.calendar_banner.isVisible()
