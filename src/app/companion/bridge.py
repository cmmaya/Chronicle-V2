"""The companion's only door into the app (BU223).

:class:`CompanionBridge` is the one object the companion window and its views
talk to. It owns no recording logic: it wraps the session manager, and the
main window hands it the start/stop/open paths it already uses, so the
companion and the main window always do the same thing.

Signals (all emitted on the UI thread)::

    session_started(session_id: int, name: str)
    session_stopped(session_id: int)
    session_renamed(session_id: int, name: str)
    transcript_record(record: TranscriptRecord, index: int)
    recording_state(recording: bool, elapsed_s: float)

Methods::

    start_session() -> bool          stop_session() -> bool
    rename_session(name) -> bool     open_main_window()
    active_session_id() -> int|None  session_info() -> dict|None
    transcript_records() -> list     is_live() -> bool
    get_pref(key, default=None)      set_pref(key, value)
    assistant_service, db            (properties)

``transcript_records()`` and the ``transcript_record`` index cover only the
companion's session, whatever the main window is showing.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from ..session import Session
from ..start_session_popover import default_session_name

logger = logging.getLogger(__name__)

_LIVE_STATUSES = (Session.STATUS_ACTIVE, Session.STATUS_PAUSED)
CHUNK_SECONDS = 30  # end time of a stored chunk that has no end of its own


def _parse_iso(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _make_record(text, source, start_dt, end_dt, transcript_id=None, speaker=None, session_id=None):
    from ..window import TranscriptRecord  # lazy: window.py imports this module

    label = "Mic" if source == "mic" else "System"
    time_str = start_dt.strftime("%H:%M:%S") if start_dt else ""
    display = f"[{time_str}] {label}: {text}" if time_str else f"{label}: {text}"
    return TranscriptRecord(text=text, source=source, start_dt=start_dt, end_dt=end_dt,
                            transcript_id=transcript_id, display_text=display, speaker=speaker,
                            speaker_session_id=session_id if speaker else None)


class CompanionBridge(QObject):
    """See the module docstring for the API.

    ``session_manager`` needs ``get_active_session()`` and ``db``. The
    optional callables route actions through the host (the main window):

    - ``start(name)``: start a session the way the main window's Start does;
      default calls ``session_manager.start_session(name)``.
    - ``stop()``: stop it with a background finalize; default calls
      ``session_manager.stop_session(auto_transcribe=True, background=True)``.
    - ``open_main``: show and raise the main window.
    - ``get_pref(key, default)`` / ``set_pref(key, value)``: preferences;
      default is an in-memory dict.

    The host calls :meth:`sync` after anything that may start, stop or pause
    a session, and :meth:`feed_live_result` (any thread) for every live
    transcription result.
    """

    session_started = Signal(int, str)
    session_stopped = Signal(int)
    session_renamed = Signal(int, str)
    transcript_record = Signal(object, int)
    recording_state = Signal(bool, float)
    # A companion chat answer was saved (conversation id): the main window
    # refreshes its chat log so the conversation shows there too.
    conversation_saved = Signal(int)

    _live_result = Signal(object)  # thread hop for feed_live_result

    def __init__(self, session_manager=None, *, assistant_service=None,
                 start: Optional[Callable[[str], Any]] = None,
                 stop: Optional[Callable[[], Any]] = None,
                 open_main: Optional[Callable[[], Any]] = None,
                 open_documents: Optional[Callable[..., Any]] = None,
                 get_pref: Optional[Callable[..., Any]] = None,
                 set_pref: Optional[Callable[[str, Any], Any]] = None,
                 parent=None):
        super().__init__(parent)
        self.session_manager = session_manager
        self._assistant_service = assistant_service
        self._start = start
        self._stop = stop
        self._open_main = open_main
        self._open_documents = open_documents
        self._get_pref = get_pref
        self._set_pref = set_pref
        self._prefs = {}
        self._session_id: Optional[int] = None
        self._display_session = None
        self._name = ""
        self._records: list = []
        self._ticker = QTimer(self)
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self._emit_recording_state)
        self._live_result.connect(self._append_live_result, Qt.QueuedConnection)

    # -- what the companion reads ------------------------------------------

    @property
    def db(self):
        return getattr(self.session_manager, "db", None)

    @property
    def assistant_service(self):
        return self._assistant_service

    @assistant_service.setter
    def assistant_service(self, service):
        self._assistant_service = service

    def active_session_id(self) -> Optional[int]:
        """The companion's session: the one recording or paused, else None."""
        return self._session_id

    def is_live(self) -> bool:
        return self._session_id is not None

    def transcript_records(self) -> list:
        """The companion session's records so far (a copy), oldest first."""
        return list(self._records)

    def session_info(self) -> Optional[dict]:
        """``{"id", "name", "started_at", "folder"}`` for the companion's
        session (``folder`` is a name or None), or None if there is no display session."""
        session = self._live_session() or self._display_session
        if session is None:
            return None
        folder = None
        db = self.db
        try:
            row = db.get_session(session.id) if db is not None else None
            folder_id = (row or {}).get("folder_id")
            if folder_id is not None:
                folder = (db.get_folder(folder_id) or {}).get("name")
        except Exception:  # noqa: BLE001 - a chip is not worth an error
            logger.debug("Could not read the session folder", exc_info=True)
        return {"id": session.id, "name": session.name,
                "started_at": session.start_time, "folder": folder}

    def add_documents(self, parent=None):
        """Capture the displayed session before opening its existing import workflow."""
        info = self.session_info()
        if info is None or self._open_documents is None:
            return None
        return self._open_documents(info["id"], info["name"], parent)

    def get_pref(self, key: str, default=None):
        if self._get_pref is not None:
            return self._get_pref(key, default)
        return self._prefs.get(key, default)

    def set_pref(self, key: str, value) -> None:
        if self._set_pref is not None:
            self._set_pref(key, value)
        else:
            self._prefs[key] = value

    # -- what the companion does -------------------------------------------

    def start_session(self) -> bool:
        """Start recording now, named by ``default_session_name()``, with the
        Settings defaults and no pop-up. False when one is already live."""
        self.sync()
        if self._session_id is not None or self.session_manager is None:
            return False
        name = default_session_name()
        try:
            if self._start is not None:
                self._start(name)
            else:
                self.session_manager.start_session(name)
        finally:
            self.sync()
        return self._session_id is not None

    def stop_session(self) -> bool:
        """Stop the live session; finalizing runs in the background."""
        self.sync()
        if self._session_id is None:
            return False
        try:
            if self._stop is not None:
                self._stop()
            else:
                self.session_manager.stop_session(auto_transcribe=True, background=True)
        finally:
            self.sync()
        return self._session_id is None

    def rename_session(self, name: str) -> bool:
        """Rename the companion's session (same rule as All Sessions: trimmed,
        not empty, changed). True when the name changed."""
        name = (name or "").strip()
        session = self._live_session()
        if session is None or not name or name == session.name:
            return False
        try:
            if self.db is not None:
                self.db.update_session(session.id, name=name)
        except Exception:  # noqa: BLE001
            logger.exception("Could not rename session %s", session.id)
            return False
        session.name = name
        self._name = name
        self.session_renamed.emit(session.id, name)
        return True

    def open_main_window(self) -> None:
        if self._open_main is not None:
            self._open_main()

    def clear_stopped_session(self) -> None:
        """Discard the display snapshot when the companion closes."""
        if not self.is_live():
            self._display_session, self._name, self._records = None, "", []

    # -- what the host calls -----------------------------------------------

    def sync(self) -> None:
        """Re-read the session manager and emit whatever changed. Cheap and
        idempotent; call it after any start, stop, pause or resume."""
        session = self._live_session()
        new_id = session.id if session is not None else None
        if new_id != self._session_id:
            if self._session_id is not None:
                old = self._session_id
                self._session_id = None
                self.session_stopped.emit(old)
            if session is not None:
                self._display_session = session
                self._session_id, self._name = session.id, session.name
                self._records = self._stored_records(session.id)
                self.session_started.emit(session.id, session.name)
        elif session is not None and session.name != self._name:
            self._name = session.name
            self.session_renamed.emit(session.id, session.name)
        if self._session_id is not None:
            if not self._ticker.isActive():
                self._ticker.start()
        else:
            self._ticker.stop()
        self._emit_recording_state()

    def feed_live_result(self, result: dict) -> None:
        """A live transcription result (``text``, ``source``,
        ``timestamp_start``, ``timestamp_end``, ``session_id``). Safe from any
        thread: the record is built and announced on the UI thread."""
        self._live_result.emit(dict(result or {}))

    # -- internals -----------------------------------------------------------

    def _live_session(self):
        manager = self.session_manager
        session = manager.get_active_session() if manager is not None else None
        if session is None or getattr(session, "status", None) not in _LIVE_STATUSES:
            return None
        return session

    @Slot()
    def _emit_recording_state(self):
        session = self._live_session() if self._session_id is not None else None
        recording = bool(session is not None and session.status == Session.STATUS_ACTIVE)
        elapsed = 0.0
        if session is not None:
            try:
                elapsed = float(session.get_duration() or 0.0)
            except Exception:  # noqa: BLE001
                elapsed = 0.0
        self.recording_state.emit(recording, max(0.0, elapsed))

    @Slot(object)
    def _append_live_result(self, result: dict):
        if self._session_id is None:
            self.sync()
        text = (result.get("text") or "").strip()
        session_id = result.get("session_id")
        if not text or self._session_id is None:
            return
        if session_id is not None and session_id != self._session_id:
            return  # the tail of a session that already stopped
        start = _parse_iso(result.get("timestamp_start") or result.get("timestamp"))
        end = _parse_iso(result.get("timestamp_end")) or start
        source = "mic" if result.get("source") in ("mic", "microphone") else "system"
        self._add_record(_make_record(text, source, start, end))

    def _add_record(self, record):
        self._records.append(record)
        self.transcript_record.emit(record, len(self._records) - 1)

    def _stored_records(self, session_id: int) -> list:
        """What a resumed session already has, so the companion opens whole."""
        db = self.db
        if db is None:
            return []
        try:
            rows = db.get_transcripts(session_id)
        except Exception:  # noqa: BLE001
            logger.warning("Could not load the transcript of session %s", session_id, exc_info=True)
            return []
        records = []
        for row in sorted(rows, key=lambda r: r.get("timestamp") or 0):
            text = (row.get("text") or "").strip()
            if not text:
                continue
            source = "mic" if row.get("source") in ("mic", "microphone") else "system"
            start = datetime.fromtimestamp(row["timestamp"]) if row.get("timestamp") else None
            end = (datetime.fromtimestamp(row["end_timestamp"]) if row.get("end_timestamp")
                   else start + timedelta(seconds=CHUNK_SECONDS) if start else None)
            records.append(_make_record(text, source, start, end, row.get("id"),
                                        row.get("speaker"), session_id))
        return records
