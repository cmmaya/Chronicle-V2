"""The Chat home agenda and the five-minute reminder (BU247).

Qt-free so it is easy to test and to reuse for pre-meeting briefs (BU201).
Events come from providers; each provider reads its own cache and refreshes
in the background, so nothing here touches the network on the caller's
thread. Google is the only provider today; Outlook can be added as a second
:class:`AgendaProvider` without changing the agenda or the reminder.

Event titles are never logged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Dict, List, Optional, Protocol, Set, Tuple

from src.calendar_sync import events as calendar_events
from src.calendar_sync.events import CalendarEvent

REMINDER_LEAD = timedelta(minutes=5)
# Preference: show the reminder as an OS notification (on) or only in the window.
PREF_REMINDER_NOTIFY = "calendar_reminder_notifications"
WEEK_DAYS = 7

# Provider states shown by the agenda.
STATE_OFF = "off"                  # reading turned off in Settings → Calendar
STATE_DISCONNECTED = "disconnected"
STATE_CONNECTED = "connected"

# BU266: suggest a folder in the event reminder (Settings → Calendar). Default on.
PREF_SUGGEST_FOLDER = "suggest_calendar_folder"

# Item states.
PAST = "past"
NOW = "now"
UPCOMING = "upcoming"


def is_canceled_title(title: str) -> bool:
    """Outlook→Google sync copies cancelled meetings as "Canceled: …"."""
    lowered = (title or "").lstrip().casefold()
    return lowered.startswith("canceled:") or lowered.startswith("cancelled:")


class AgendaProvider(Protocol):
    """One calendar account. ``events`` reads a cache only; ``refresh``
    starts a background fetch and returns at once."""

    name: str      # "google", later "outlook"
    label: str     # shown to the user

    def state(self) -> str: ...
    def account(self) -> str: ...
    def events(self) -> List[CalendarEvent]: ...
    def refresh(self) -> None: ...
    def last_error(self) -> Optional[str]: ...


class GoogleAgendaProvider:
    """Google Calendar through BU200's shared :class:`EventCache`."""

    name = "google"
    label = "Google Calendar"

    def __init__(self, prefs: dict, cache: Optional[calendar_events.EventCache] = None):
        self._settings = calendar_events.read_settings(prefs)
        self._cache = cache

    def _cache_obj(self) -> calendar_events.EventCache:
        return self._cache or calendar_events.shared_cache()

    def state(self) -> str:
        if not self._settings["read"]:
            return STATE_OFF
        from src.calendar_sync import google_auth
        try:
            connected = google_auth.connection_state()[0] and google_auth.can_read_events()
        except Exception:  # noqa: BLE001 - unreadable keyring reads as disconnected
            connected = False
        return STATE_CONNECTED if connected else STATE_DISCONNECTED

    def account(self) -> str:
        from src.calendar_sync import google_auth
        try:
            return google_auth.connection_state()[1] or "default"
        except Exception:  # noqa: BLE001
            return "default"

    def events(self) -> List[CalendarEvent]:
        return self._cache_obj().events(self._settings["calendars"])

    def refresh(self) -> None:
        self._cache_obj().refresh(self._settings["calendars"])

    def last_error(self) -> Optional[str]:
        return self._cache_obj().last_error


def providers_for(prefs: dict) -> List[AgendaProvider]:
    """Every calendar provider Chronicle knows. Outlook is not built yet."""
    return [GoogleAgendaProvider(prefs)]


# ---------------------------------------------------------------- agenda

@dataclass(frozen=True)
class AgendaItem:
    event: CalendarEvent
    provider: str
    account: str
    state: str                    # PAST, NOW or UPCOMING
    all_day: bool = False         # BU265: whole local days ("All day", never 00:00–00:00)

    @property
    def occurrence_id(self) -> str:
        # Google's singleEvents ids are unique per occurrence of a series;
        # the calendar id keeps two calendars' copies apart.
        return f"{self.event.calendar_id}:{self.event.id}"


@dataclass
class AgendaDay:
    day: date
    label: str
    items: List[AgendaItem] = field(default_factory=list)


@dataclass
class Agenda:
    state: str                    # best provider state
    days: List[AgendaDay]
    error: Optional[str] = None   # last refresh problem; the cache is still shown

    @property
    def empty(self) -> bool:
        return not any(d.items for d in self.days)


def day_label(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today + timedelta(days=1):
        return "Tomorrow"
    return f"{day:%A} {day.day} {day:%b}"


def is_all_day(event: CalendarEvent, zone) -> bool:
    """Outlook→Google sync turns all-day events into midnight-to-midnight
    timed events; treat whole local days as all-day."""
    start, end = event.start.astimezone(zone), event.end.astimezone(zone)
    return (start.time() == time() and end.time() == time()
            and end - start >= timedelta(hours=23))


def next_items(agenda: Agenda, count: int = 4) -> List[AgendaItem]:
    """BU265 cards: the running (timed) event first, then what comes next
    in time order. Past items are left out; all-day events keep their day."""
    items = [i for d in agenda.days for i in d.items if i.state != PAST]
    items.sort(key=lambda i: (not (i.state == NOW and not i.all_day), i.event.start))
    return items[:count]


def item_state(event: CalendarEvent, now: datetime) -> str:
    if event.end <= now:
        return PAST
    if event.start <= now:
        return NOW
    return UPCOMING


def build_days(tagged: List[Tuple[CalendarEvent, str, str]], now: datetime,
               days: int = 1) -> List[AgendaDay]:
    """Group events into local days from today (earlier events included)
    through ``days`` days. ``now`` must be timezone-aware: its zone decides
    where a day starts and ends."""
    zone = now.tzinfo
    today = now.date()
    result = [AgendaDay(today + timedelta(days=i), day_label(today + timedelta(days=i), today))
              for i in range(days)]
    by_day = {d.day: d for d in result}
    seen: Set[Tuple[str, str, str]] = set()
    for event, provider, account in sorted(tagged, key=lambda t: t[0].start):
        if is_canceled_title(event.title):
            continue
        key = (provider, event.calendar_id, event.id)
        if key in seen:
            continue
        seen.add(key)
        local_day = event.start.astimezone(zone).date()
        if local_day < today and event.end > datetime.combine(today, time(), zone):
            local_day = today  # started yesterday, still running today
        target = by_day.get(local_day)
        if target is not None:
            target.items.append(AgendaItem(event, provider, account, item_state(event, now),
                                           is_all_day(event, zone)))
    return result


def build_agenda(providers: List[AgendaProvider], now: datetime, days: int = 1,
                 refresh: bool = True) -> Agenda:
    """The agenda from cached events. Starts background refreshes when asked."""
    states = []
    tagged: List[Tuple[CalendarEvent, str, str]] = []
    error = None
    for provider in providers:
        state = provider.state()
        states.append(state)
        if state != STATE_CONNECTED:
            continue
        if refresh:
            provider.refresh()
        account = provider.account()
        tagged.extend((e, provider.name, account) for e in provider.events())
        error = error or provider.last_error()
    if STATE_CONNECTED in states:
        state = STATE_CONNECTED
    elif STATE_DISCONNECTED in states:
        state = STATE_DISCONNECTED
    else:
        state = STATE_OFF
    return Agenda(state, build_days(tagged, now, days) if state == STATE_CONNECTED else [], error)


# ---------------------------------------------------------------- reminder

class ReminderTracker:
    """Which events need the five-minute banner. Each occurrence is shown once
    per app run, however often the cache refreshes; an event moved to another
    time is a new occurrence and is reminded again."""

    def __init__(self, lead: timedelta = REMINDER_LEAD):
        self.lead = lead
        self._shown: Set[Tuple[str, str, str]] = set()

    @staticmethod
    def key(item: AgendaItem) -> Tuple[str, str, str]:
        return (item.provider, item.occurrence_id, item.event.start.isoformat())

    def due(self, agenda: Agenda, now: datetime) -> List[AgendaItem]:
        """Items starting within the lead time that weren't reminded yet,
        soonest first. Calling this marks them as reminded."""
        found: Dict[Tuple[str, str, str], AgendaItem] = {}
        for day in agenda.days:
            for item in day.items:
                if now < item.event.start <= now + self.lead:
                    key = self.key(item)
                    if key not in self._shown:
                        found[key] = item
        self._shown.update(found)
        return sorted(found.values(), key=lambda i: i.event.start)
