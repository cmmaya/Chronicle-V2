"""Calendar reminders as OS desktop notifications, with the in-window banner as fallback."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

START = datetime(2026, 12, 21, 15, tzinfo=timezone.utc)


@pytest.fixture
def reminder(request):
    from PySide6.QtWidgets import QApplication
    from src.app.workspace.agenda import ReminderBanner
    from src.calendar_sync.agenda import AgendaItem
    from src.calendar_sync.events import CalendarEvent
    from src.storage.database import Database

    app = QApplication.instance() or QApplication([])
    db = Database(":memory:")
    db.connect()
    db.create_folder("Algorithms")
    prefs, opened, shown = {}, [], []

    def notify(title, message, on_click=None):
        shown.append((title, message, on_click))
        return getattr(request, "param", True)

    host = SimpleNamespace(session_manager=SimpleNamespace(db=db), _read_preferences=lambda: prefs,
                           _open_session_overview=opened.append, _show_desktop_notification=notify)
    banner = ReminderBanner(host)
    event = CalendarEvent("lectures_20261221T150000Z", "class", "Algorithms · Lecture 12",
                          START, START + timedelta(hours=1))
    item = AgendaItem(event, "google", "student", "upcoming")
    yield SimpleNamespace(banner=banner, item=item, prefs=prefs, opened=opened, shown=shown, db=db)
    banner.close()
    db.disconnect()
    app.processEvents()


def test_reminder_goes_to_the_desktop_and_a_click_prepares(reminder):
    reminder.banner.show_items([reminder.item], START - timedelta(minutes=5))
    assert not reminder.banner.isVisible()
    title, message, on_click = reminder.shown[-1]
    assert title == "Upcoming event"
    assert "Algorithms · Lecture 12" in message and "starts in 5 min" in message
    assert "Folder: Algorithms (suggested)" in message
    on_click()  # the user clicks the notification
    assert reminder.opened, "Prepare opens the session overview"
    # The folder move can still be undone from the banner.
    assert reminder.banner.isVisible() and reminder.banner.undo_button.isVisibleTo(reminder.banner)
    assert reminder.banner.message.text() == "Moved to Algorithms"


def test_setting_off_keeps_the_banner(reminder):
    from src.calendar_sync.agenda import PREF_REMINDER_NOTIFY

    reminder.prefs[PREF_REMINDER_NOTIFY] = False
    reminder.banner.show_items([reminder.item], START - timedelta(minutes=5))
    assert reminder.shown == []
    assert reminder.banner.isVisible()


@pytest.mark.parametrize("reminder", [False], indirect=True)
def test_no_system_tray_falls_back_to_the_banner(reminder):
    reminder.banner.show_items([reminder.item], START - timedelta(minutes=5))
    assert reminder.shown  # tried the desktop first
    assert reminder.banner.isVisible()


def test_notification_click_raises_and_runs_its_action():
    from src.app.main_window.preferences_mixin import PreferencesMixin

    calls = []
    host = SimpleNamespace(_raise_main_window=lambda: calls.append("raise"),
                           _desktop_notification_action=lambda: calls.append("action"))
    PreferencesMixin._on_desktop_notification_clicked(host)
    PreferencesMixin._on_desktop_notification_clicked(host)  # a second click only raises
    assert calls == ["raise", "action", "raise"]
