"""Create Google Calendar events from due dates (BU132) and read upcoming
events to prepare sessions (BU200).

An :class:`EventDraft` is what the user confirmed in the event dialog. No
time means an all-day event (``end.date`` is exclusive, so it is the next
day); a start time with no end means one hour. Events go to the primary
calendar with the calendar's default reminders, and carry the Chronicle
session ID and entry fingerprint as private extended properties.

Event bodies are never logged: they hold the user's meeting content.
"""
from __future__ import annotations

import json
import logging
import threading
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional

import requests

from src import paths
from src.calendar_sync import google_auth
from src.calendar_sync.google_auth import GoogleAuthExpired

logger = logging.getLogger(__name__)

EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
HTTP_TIMEOUT_SECONDS = 10
DEFAULT_DURATION = timedelta(hours=1)
MAX_TITLE_CHARS = 1024
MAX_DESCRIPTION_CHARS = 8000


class CalendarError(Exception):
    """A Calendar API call failed; the message is meant for the user."""


@dataclass(frozen=True)
class CreatedEvent:
    id: str
    html_link: str


def _local_timezone_name() -> Optional[str]:
    """The machine's IANA zone name, or None when the OS does not expose one."""
    tzinfo = datetime.now().astimezone().tzinfo
    key = getattr(tzinfo, "key", None)  # zoneinfo.ZoneInfo
    if key:
        return key
    name = tzinfo.tzname(None) if tzinfo else None
    # Windows gives names such as "SA Pacific Standard Time", not IANA ones.
    return name if name and "/" in name else None


@dataclass
class EventDraft:
    title: str
    description: str
    date: Optional[date]
    start_time: Optional[time] = None
    end_time: Optional[time] = None

    def validate(self) -> List[str]:
        """Messages for everything that stops the draft from becoming an event."""
        problems = []
        title = (self.title or "").strip()
        if not title:
            problems.append("Enter a title.")
        elif len(title) > MAX_TITLE_CHARS:
            problems.append(f"The title is longer than {MAX_TITLE_CHARS:,} characters.")
        if len(self.description or "") > MAX_DESCRIPTION_CHARS:
            problems.append(
                f"The description is longer than {MAX_DESCRIPTION_CHARS:,} characters."
            )
        if self.date is None:
            problems.append("Choose a date.")
        if self.end_time is not None and self.start_time is None:
            problems.append("Set a start time before an end time.")
        elif (self.start_time is not None and self.end_time is not None
              and self.end_time <= self.start_time):
            problems.append("The end time must be after the start time.")
        return problems

    def to_event_body(self, session_id: int, fingerprint: str) -> dict:
        body = {
            "summary": (self.title or "").strip(),
            "description": self.description or "",
            "reminders": {"useDefault": True},
            "extendedProperties": {"private": {
                "chronicle_session_id": str(session_id),
                "chronicle_fingerprint": fingerprint,
            }},
        }
        if self.start_time is None:
            body["start"] = {"date": self.date.isoformat()}
            body["end"] = {"date": (self.date + timedelta(days=1)).isoformat()}
            return body

        start = datetime.combine(self.date, self.start_time).astimezone()
        if self.end_time is not None:
            end = datetime.combine(self.date, self.end_time).astimezone()
        else:
            end = (datetime.combine(self.date, self.start_time) + DEFAULT_DURATION).astimezone()
        zone = _local_timezone_name()
        for key, moment in (("start", start), ("end", end)):
            body[key] = {"dateTime": moment.isoformat(timespec="seconds")}
            if zone:
                body[key]["timeZone"] = zone
        return body


def _error_reason(response: requests.Response) -> str:
    try:
        error = response.json().get("error") or {}
        errors = error.get("errors") or []
        return str((errors[0].get("reason") if errors else "") or error.get("status") or "")
    except (ValueError, AttributeError):
        return ""


def _send(method: str, url: str, **kwargs) -> requests.Response:
    """One authorized request; a 401 refreshes the token and retries once."""
    for attempt in range(2):
        token = google_auth.get_access_token(force_refresh=attempt > 0)
        try:
            response = requests.request(
                method, url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=HTTP_TIMEOUT_SECONDS,
                **kwargs,
            )
        except requests.RequestException as exc:
            logger.warning("Calendar request failed: %s", type(exc).__name__)
            raise CalendarError(
                "Could not reach Google Calendar. Check your internet connection and try again."
            ) from None
        if response.status_code != 401:
            break
        logger.info("Calendar request got 401 (attempt %d)", attempt + 1)
    if response.status_code == 401:
        raise GoogleAuthExpired("Reconnect your Google account.")
    if response.status_code == 403 and _error_reason(response) in (
        "insufficientPermissions", "PERMISSION_DENIED",
    ):
        raise GoogleAuthExpired(
            "Chronicle is not allowed to add Calendar events. Reconnect your "
            "Google account and allow Calendar access."
        )
    return response


def _raise_for_status(response: requests.Response, action: str) -> None:
    if 200 <= response.status_code < 300:
        return
    reason = _error_reason(response)
    logger.warning("Calendar %s failed: HTTP %s %s", action, response.status_code, reason)
    if response.status_code == 429 or reason in ("rateLimitExceeded", "userRateLimitExceeded"):
        raise CalendarError("Google Calendar is busy. Wait a minute and try again.")
    if response.status_code >= 500:
        raise CalendarError("Google Calendar is not responding right now. Try again later.")
    detail = f"HTTP {response.status_code}" + (f", {reason}" if reason else "")
    raise CalendarError(f"Google Calendar could not {action} ({detail}).")


def create_event(draft: EventDraft, session_id: int, fingerprint: str) -> CreatedEvent:
    """Insert ``draft`` into the primary calendar.

    Raises :class:`GoogleAuthExpired` when access was revoked or lacks the
    Calendar permission, and :class:`CalendarError` for everything else.
    """
    problems = draft.validate()
    if problems:
        raise CalendarError(problems[0])
    response = _send("POST", EVENTS_URL, json=draft.to_event_body(session_id, fingerprint))
    _raise_for_status(response, "create the event")
    try:
        data = response.json()
        created = CreatedEvent(id=str(data["id"]), html_link=str(data.get("htmlLink") or ""))
    except (ValueError, KeyError, TypeError):
        raise CalendarError("Google Calendar sent an unexpected reply.") from None
    logger.info("Calendar event created for session %s", session_id)
    return created


def event_exists(event_id: str) -> bool:
    """Whether the event is still in the primary calendar (not deleted)."""
    response = _send("GET", f"{EVENTS_URL}/{requests.utils.quote(event_id, safe='')}")
    if response.status_code in (404, 410):
        return False
    _raise_for_status(response, "look up the event")
    try:
        return response.json().get("status") != "cancelled"
    except (ValueError, AttributeError):
        raise CalendarError("Google Calendar sent an unexpected reply.") from None


# ------------------------------------------------------------ reading (BU200)
#
# Upcoming events are fetched in a background thread, kept in memory and in a
# small JSON cache in the data folder, so the start pop-up reads them instantly
# and works offline. Event titles are never logged.

CALENDAR_LIST_URL = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/{}/events"
REFRESH_SECONDS = 5 * 60
LOOKAHEAD = timedelta(hours=36)
UP_NEXT_WINDOW = timedelta(minutes=60)
# A session started up to this long before an event begins belongs to it.
EARLY_START = timedelta(minutes=10)

PREF_READ = "calendar_read_enabled"        # bool, default True
PREF_CALENDARS = "calendar_read_ids"       # [calendar id], default ["primary"]
PREF_AUTOFILL = "calendar_autofill"        # bool, default True
PREF_RULES = "calendar_folder_rules"       # [{"contains": str, "folder": str}]


@dataclass(frozen=True)
class CalendarEvent:
    id: str
    calendar_id: str
    title: str
    start: datetime          # timezone-aware
    end: datetime
    attendees: tuple = ()    # display names or emails, organizer excluded

    def to_json(self) -> dict:
        return {"id": self.id, "calendar_id": self.calendar_id, "title": self.title,
                "start": self.start.isoformat(), "end": self.end.isoformat(),
                "attendees": list(self.attendees)}

    @classmethod
    def from_json(cls, data: dict) -> "CalendarEvent":
        return cls(str(data["id"]), str(data["calendar_id"]), str(data["title"]),
                   datetime.fromisoformat(data["start"]), datetime.fromisoformat(data["end"]),
                   tuple(data.get("attendees") or ()))


@dataclass(frozen=True)
class CalendarInfo:
    id: str
    name: str
    primary: bool = False


def read_settings(prefs: dict) -> dict:
    """The BU200 preferences with friendly defaults filled in."""
    rules = []
    for rule in prefs.get(PREF_RULES) or []:
        if isinstance(rule, dict) and str(rule.get("contains", "")).strip() \
                and str(rule.get("folder", "")).strip():
            rules.append({"contains": str(rule["contains"]).strip(),
                          "folder": str(rule["folder"]).strip()})
    calendars = [str(c) for c in (prefs.get(PREF_CALENDARS) or []) if str(c)]
    return {
        "read": prefs.get(PREF_READ, True) is not False,
        "calendars": calendars or ["primary"],
        "autofill": prefs.get(PREF_AUTOFILL, True) is not False,
        "rules": rules,
    }


def parse_rules(text: str) -> List[dict]:
    """``Calculus -> Calculus II`` lines into rules; other lines are ignored."""
    rules = []
    for line in (text or "").splitlines():
        if "->" not in line:
            continue
        contains, folder = (part.strip() for part in line.split("->", 1))
        if contains and folder:
            rules.append({"contains": contains, "folder": folder})
    return rules


def format_rules(rules: List[dict]) -> str:
    return "\n".join(f"{r['contains']} -> {r['folder']}" for r in rules)


def folder_for(title: str, rules: List[dict]) -> Optional[str]:
    """Folder name of the first rule whose text the title contains (any case)."""
    lowered = (title or "").casefold()
    for rule in rules:
        if rule["contains"].casefold() in lowered:
            return rule["folder"]
    return None


def current_event(events: List[CalendarEvent], now: datetime) -> Optional[CalendarEvent]:
    """The event a session started at ``now`` belongs to: running, or starting
    within a few minutes. The one that started last wins."""
    candidates = [e for e in events if e.start - EARLY_START <= now < e.end]
    return max(candidates, key=lambda e: e.start) if candidates else None


def next_event(events: List[CalendarEvent], now: datetime,
               window: timedelta = UP_NEXT_WINDOW) -> Optional[CalendarEvent]:
    """The next event starting within ``window`` that isn't the current one."""
    upcoming = [e for e in events if now + EARLY_START <= e.start <= now + window]
    return min(upcoming, key=lambda e: e.start) if upcoming else None


def _parse_moment(value: dict) -> Optional[datetime]:
    if not isinstance(value, dict) or "dateTime" not in value:
        return None  # all-day events are not sessions
    try:
        moment = datetime.fromisoformat(str(value["dateTime"]).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.astimezone()


def parse_event(item: dict, calendar_id: str) -> Optional[CalendarEvent]:
    """One Calendar API event, or None for all-day, cancelled or declined ones."""
    if item.get("status") == "cancelled" or not item.get("id"):
        return None
    start, end = _parse_moment(item.get("start")), _parse_moment(item.get("end"))
    if start is None or end is None:
        return None
    attendees = []
    for person in item.get("attendees") or []:
        if person.get("self"):
            if person.get("responseStatus") == "declined":
                return None
            continue
        if person.get("resource"):
            continue
        name = str(person.get("displayName") or person.get("email") or "").strip()
        if name:
            attendees.append(name)
    title = str(item.get("summary") or "").strip() or "Untitled event"
    lowered = title.casefold()
    if lowered.startswith("canceled:") or lowered.startswith("cancelled:"):
        return None  # Outlook sync keeps cancelled meetings with this prefix
    return CalendarEvent(str(item["id"]), calendar_id, title, start, end, tuple(attendees))


def _read_json(response: requests.Response, action: str) -> dict:
    _raise_for_status(response, action)
    try:
        data = response.json()
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    raise CalendarError("Google Calendar sent an unexpected reply.")


def _read_denied(exc: GoogleAuthExpired) -> GoogleAuthExpired:
    return GoogleAuthExpired(
        "Reconnect your Google account in Settings → Calendar so Chronicle can read your events.")


def list_calendars() -> List[CalendarInfo]:
    """Calendars the account can see, primary first."""
    try:
        data = _read_json(_send("GET", CALENDAR_LIST_URL, params={"minAccessRole": "reader"}),
                          "list your calendars")
    except GoogleAuthExpired as exc:
        raise _read_denied(exc) from None
    calendars = [CalendarInfo(str(c["id"]), str(c.get("summaryOverride") or c.get("summary") or c["id"]),
                              bool(c.get("primary")))
                 for c in data.get("items") or [] if c.get("id")]
    return sorted(calendars, key=lambda c: (not c.primary, c.name.casefold()))


def list_events(calendar_ids: List[str], now: Optional[datetime] = None,
                lookahead: timedelta = LOOKAHEAD, max_results: int = 50) -> List[CalendarEvent]:
    """Timed events from now (including ones already running) up to ``lookahead``."""
    now = now or datetime.now(timezone.utc)
    events: List[CalendarEvent] = []
    for calendar_id in calendar_ids:
        url = CALENDAR_EVENTS_URL.format(requests.utils.quote(calendar_id, safe=""))
        params = {"timeMin": now.isoformat(), "timeMax": (now + lookahead).isoformat(),
                  "singleEvents": "true", "orderBy": "startTime", "maxResults": max_results}
        try:
            data = _read_json(_send("GET", url, params=params), "read your events")
        except GoogleAuthExpired as exc:
            raise _read_denied(exc) from None
        for item in data.get("items") or []:
            event = parse_event(item, calendar_id)
            if event is not None:
                events.append(event)
    return sorted(events, key=lambda e: e.start)


# The agenda (BU247) shows today from midnight plus the next seven days.
AGENDA_DAYS = 8


def list_agenda_events(calendar_ids: List[str], now: Optional[datetime] = None) -> List[CalendarEvent]:
    """Events from local midnight today through the next week, including
    ones that already ended today. Used by the shared cache."""
    now = now or datetime.now().astimezone()
    midnight = datetime.combine(now.date(), time(), now.tzinfo)
    return list_events(calendar_ids, now=midnight, lookahead=timedelta(days=AGENDA_DAYS),
                       max_results=250)


def cache_path() -> Path:
    return paths.data_dir() / "calendar_cache.json"


class EventCache:
    """Upcoming events for the start pop-up: read instantly, refreshed in the
    background at most every ``REFRESH_SECONDS``, kept on disk for offline use."""

    def __init__(self, fetch: Callable = list_agenda_events, path: Optional[Path] = None):
        self._fetch = fetch
        self._path = path
        self._lock = threading.Lock()
        self._events: Optional[List[CalendarEvent]] = None
        self._key: Optional[tuple] = None
        self._fetched_at = 0.0
        self._thread: Optional[threading.Thread] = None
        self.last_error: Optional[str] = None

    def _file(self) -> Path:
        return self._path or cache_path()

    def _load(self) -> List[CalendarEvent]:
        try:
            data = json.loads(self._file().read_text(encoding="utf-8"))
            return [CalendarEvent.from_json(e) for e in data.get("events") or []]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []

    def events(self, calendar_ids: List[str]) -> List[CalendarEvent]:
        """Cached events of these calendars; never touches the network."""
        with self._lock:
            if self._events is None:
                self._events = self._load()
            wanted = set(calendar_ids)
            return [e for e in self._events if e.calendar_id in wanted]

    def refresh(self, calendar_ids: List[str], force: bool = False) -> bool:
        """Start a background refresh unless one ran recently or is running."""
        key = tuple(calendar_ids)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            fresh = _time.monotonic() - self._fetched_at < REFRESH_SECONDS
            if fresh and key == self._key and not force:
                return False
            self._thread = threading.Thread(
                target=self._run, args=(list(calendar_ids), key), daemon=True,
                name="calendar-refresh")
            self._thread.start()
            return True

    def wait(self, timeout: float = 5.0) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _run(self, calendar_ids: List[str], key: tuple) -> None:
        try:
            fetched = self._fetch(calendar_ids)
        except Exception as exc:  # noqa: BLE001 - keep the cache, remember why
            logger.info("Calendar refresh failed: %s", type(exc).__name__)
            self.last_error = str(exc) if isinstance(exc, (CalendarError, GoogleAuthExpired)) \
                else "Could not read your calendar."
            with self._lock:
                self._fetched_at = _time.monotonic()
                self._key = key
            return
        with self._lock:
            self._events = list(fetched)
            self._fetched_at = _time.monotonic()
            self._key = key
            self.last_error = None
            try:
                self._file().write_text(json.dumps(
                    {"events": [e.to_json() for e in self._events]}), encoding="utf-8")
            except OSError as exc:
                logger.warning("Could not save the calendar cache: %s", type(exc).__name__)

    def clear(self) -> None:
        with self._lock:
            self._events = []
            self._fetched_at = 0.0
            self._key = None
            try:
                self._file().unlink()
            except OSError:
                pass


_cache: Optional[EventCache] = None


def shared_cache() -> EventCache:
    global _cache
    if _cache is None:
        _cache = EventCache()
    return _cache


def session_suggestion(prefs: dict, now: Optional[datetime] = None,
                       cache: Optional[EventCache] = None) -> dict:
    """What the start pop-up shows: ``{"current": event|None, "next": event|None,
    "folder": name|None, "autofill": bool}``. Never blocks: it reads the cache
    and, when connected with read access, starts a background refresh."""
    empty = {"current": None, "next": None, "folder": None, "autofill": False}
    settings = read_settings(prefs)
    if not settings["read"]:
        return empty
    try:
        connected = google_auth.connection_state()[0] and google_auth.can_read_events()
    except Exception:  # noqa: BLE001 - unreadable keyring reads as not connected
        connected = False
    if not connected:
        return empty
    cache = cache or shared_cache()
    cache.refresh(settings["calendars"])
    now = now or datetime.now().astimezone()
    events = cache.events(settings["calendars"])
    current = current_event(events, now)
    return {"current": current, "next": next_event(events, now),
            "folder": folder_for(current.title, settings["rules"]) if current else None,
            "autofill": settings["autofill"]}
