"""BU223 Companion window shell: bridge, pluggable views, start/stop, routing."""
import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox

from src.app import theme
from src.app.companion import CompanionBridge, CompanionView, CompanionWindow, VIEW_NAMES
from src.app.companion import bridge as bridge_module
from src.app.companion.chat_view import ChatEntry
from src.app.companion.views import load_view_class
from src.app.companion.window import GEOMETRY_PREF, IDLE_TITLE, ON_TOP_PREF, format_elapsed
from src.app.session import Session
from src.storage.database import Database

NAME = "Session 2026-12-07 10:00"


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture(autouse=True)
def fixed_name(monkeypatch):
    monkeypatch.setattr(bridge_module, "default_session_name", lambda: NAME)


class FakeSession:
    def __init__(self, session_id, name):
        self.id, self.name = session_id, name
        self.status = Session.STATUS_ACTIVE
        self.start_time = datetime.now() - timedelta(seconds=65)
        self.end_time = None

    def get_duration(self):
        return (datetime.now() - self.start_time).total_seconds()


class FakeSessionManager:
    """Records like SessionManager: a db row per session, stop flags it for a
    finalize that runs in the background."""

    def __init__(self, db):
        self.db = db
        self.current = None
        self.started = []
        self.stops = []

    def get_active_session(self):
        return self.current

    def start_session(self, name, **kwargs):
        session_id = self.db.create_session(name, datetime.now())
        self.current = FakeSession(session_id, name)
        self.started.append((name, kwargs))
        return self.current

    def stop_session(self, **kwargs):
        self.stops.append(kwargs)
        session, self.current = self.current, None
        self.db.update_session(session.id, needs_finalize=1, status=Session.STATUS_STOPPED)
        return session


@pytest.fixture
def manager(db):
    return FakeSessionManager(db)


@pytest.fixture
def bridge(app, manager):
    return CompanionBridge(manager)


@pytest.fixture
def window(bridge):
    win = CompanionWindow(bridge)
    yield win
    win.close_quietly()
    win.deleteLater()


def spy(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls


# -- start / stop ---------------------------------------------------------------

def test_start_names_the_session_and_shows_stop(window, bridge, manager, db):
    started = spy(bridge.session_started)
    window.start_button.click()

    assert manager.started[0][0] == NAME
    session_id = manager.current.id
    assert started == [(session_id, NAME)]
    assert db.get_session(session_id)["name"] == NAME
    assert window.windowTitle() == NAME
    assert window.title.label.text() == NAME
    assert window.start_button.property("live") is True
    assert window.start_button.accessibleName() == "Stop recording"
    assert re.fullmatch(r"01:0\d", window.start_button.text())
    assert window.ask_input.isEnabled()
    assert window.body.currentWidget() is window.view("notes")
    assert all(view.session_id == session_id for view in window.views.values())


def test_stop_goes_back_to_idle_with_a_background_finalize(window, bridge, manager, db):
    stopped = spy(bridge.session_stopped)
    window.start_button.click()
    session_id = manager.current.id
    window.start_button.click()

    assert manager.stops == [{"auto_transcribe": True, "background": True}]
    assert db.get_session(session_id)["needs_finalize"] == 1
    assert stopped == [(session_id,)]
    assert not bridge.is_live()
    assert window.windowTitle() == "Chronicle"
    assert window.title.label.text() == IDLE_TITLE
    assert window.start_button.text() == "Start"
    assert window.body.currentWidget() is window.idle_page
    assert not window.ask_input.isEnabled()
    assert all(view.session_id is None for view in window.views.values())


def test_start_through_the_host_path_and_no_double_start(app, manager):
    calls = []
    bridge = CompanionBridge(manager, start=lambda name: (calls.append(name),
                                                          manager.start_session(name)))
    assert bridge.start_session() is True
    assert bridge.start_session() is False  # already live
    assert calls == [NAME]


def test_recording_state_reports_elapsed_and_pause(bridge, manager):
    states = spy(bridge.recording_state)
    bridge.start_session()
    assert states[-1][0] is True and states[-1][1] >= 65
    manager.current.status = Session.STATUS_PAUSED
    bridge.sync()
    assert states[-1][0] is False
    assert bridge.is_live()  # paused is still the companion's session
    assert format_elapsed(65) == "01:05" and format_elapsed(3723) == "1:02:03"


# -- title -------------------------------------------------------------------------

def test_rename_in_place_updates_db_and_window_title(window, bridge, manager, db):
    window.start_button.click()
    renamed = spy(bridge.session_renamed)
    window.title.start_editing()
    assert window.title.currentWidget() is window.title.edit
    window.title.edit.setText("  Product launch  ")
    window.title.edit.returnPressed.emit()

    session_id = manager.current.id
    assert renamed == [(session_id, "Product launch")]
    assert db.get_session(session_id)["name"] == "Product launch"
    assert manager.current.name == "Product launch"
    assert window.windowTitle() == "Product launch"
    assert window.title.currentWidget() is window.title.label


def test_rename_rules_and_rename_from_elsewhere(window, bridge, manager):
    assert bridge.rename_session("Nothing is live") is False
    window.title.start_editing()
    assert window.title.currentWidget() is window.title.label  # idle: not editable
    bridge.start_session()
    assert bridge.rename_session("   ") is False
    assert bridge.rename_session(NAME) is False
    manager.current.name = "Renamed in the main window"
    bridge.sync()
    assert window.windowTitle() == "Renamed in the main window"


# -- transcript ----------------------------------------------------------------------

def test_live_transcript_records_reach_the_bridge_signal(app, window, bridge, manager):
    bridge.start_session()
    session_id = manager.current.id
    records = spy(bridge.transcript_record)
    start = datetime(2026, 12, 7, 10, 0, 5)

    def worker():  # the live callback runs off the UI thread
        bridge.feed_live_result({"text": "We ship on Friday.", "source": "mic",
                                 "timestamp_start": start.isoformat(),
                                 "timestamp_end": (start + timedelta(seconds=4)).isoformat(),
                                 "session_id": session_id})
        bridge.feed_live_result({"text": "Late tail of another session", "source": "system",
                                 "timestamp_start": start.isoformat(), "session_id": session_id + 99})

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    app.processEvents()

    assert len(records) == 1
    record, index = records[0]
    assert index == 0
    assert (record.text, record.source, record.start_dt) == ("We ship on Friday.", "mic", start)
    assert record.display_text == "[10:00:05] Mic: We ship on Friday."
    assert bridge.transcript_records() == [record]
    assert "We ship on Friday." in window.view("transcript").text.toPlainText()


def test_a_session_already_live_opens_with_its_stored_transcript(app, manager, db):
    manager.start_session(NAME)
    db.add_transcript(manager.current.id, datetime(2026, 12, 7, 10, 0, 0), "Earlier words", "microphone")
    bridge = CompanionBridge(manager)
    window = CompanionWindow(bridge)
    try:
        assert [r.text for r in bridge.transcript_records()] == ["Earlier words"]
        assert window.windowTitle() == NAME
        assert window.body.currentWidget() is window.view("notes")
    finally:
        window.close_quietly()


# -- views -------------------------------------------------------------------------

def test_views_are_pluggable_modules_found_by_name(window):
    assert VIEW_NAMES == ("notes", "transcript", "chat")
    for name in VIEW_NAMES:
        cls = load_view_class(name)
        assert issubclass(cls, CompanionView) and cls.name == name and cls.title and cls.icon
        view = window.view(name)
        assert isinstance(view, cls)
        assert view.bridge is window.bridge and view.shell is window
    assert window.view("missing") is None


def test_chat_placeholder_offers_the_bu227_api(window):
    chat = window.view("chat")
    entry = chat.post_auto_answer("When do we ship?", "10:01")
    assert isinstance(entry, ChatEntry)
    entry.append("On ")
    entry.append("Friday.")
    entry.finish(object())
    assert entry.text == "On Friday." and entry.done
    failed = chat.explain("quicksort", [])
    failed.fail("No AI service is set up.")
    assert failed.error and failed.done


def test_switching_views_and_ask_anything_routes_to_chat(window, bridge):
    assert window.show_view("chat") is False  # idle: remembered, not shown
    assert window.body.currentWidget() is window.idle_page
    assert not any(b.isEnabled() for b in window._buttons.values())

    bridge.start_session()
    assert window.body.currentWidget() is window.view("chat")
    window._buttons["transcript"].click()
    assert window.current_view_name() == "transcript"
    assert window.body.currentWidget() is window.view("transcript")
    assert window._buttons["transcript"].isChecked() and not window._buttons["notes"].isChecked()

    asked = spy(window.question_submitted)
    window.ask_input.setText("  What did we decide?  ")
    window.ask_input.returnPressed.emit()
    assert asked == [("What did we decide?",)]
    assert window.current_view_name() == "chat"
    assert window.body.currentWidget() is window.view("chat")
    assert window.view("chat").entries[-1].question == "What did we decide?"
    assert window.ask_input.text() == ""


def test_a_view_can_switch_to_another_and_show_unread(window, bridge):
    bridge.start_session()
    transcript = window.view("transcript")
    transcript.shell.show_view("chat")
    assert window.current_view_name() == "chat"
    window.view("chat").unread_changed.emit(3)
    assert not window._badges["chat"].isHidden() and window._badges["chat"].text() == "3"
    window.view("chat").unread_changed.emit(0)
    assert window._badges["chat"].isHidden()


# -- closing, geometry, on top -------------------------------------------------------

def test_close_while_recording_defaults_to_keep_recording(window, bridge, manager, monkeypatch):
    window.show()
    bridge.start_session()
    box, keep, stop = window.close_prompt()
    assert box.defaultButton() is keep and box.escapeButton() is keep
    assert keep.text() == "Keep recording" and stop.text() == "Stop and close"

    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)  # dismissed: no button clicked
    window.close()
    assert not window.isVisible()
    assert manager.current is not None and manager.stops == []


def test_close_and_stop_finalizes_in_the_background(window, bridge, manager, monkeypatch):
    window.show()
    bridge.start_session()

    def pick_stop(self):
        self.done(0)
        for button in self.buttons():
            if button.text() == "Stop and close":
                button.click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", pick_stop)
    window.close()
    assert manager.current is None
    assert manager.stops == [{"auto_transcribe": True, "background": True}]


def test_opens_docked_right_and_remembers_geometry(app, bridge):
    window = CompanionWindow(bridge)
    window.show()
    screen = window.screen().availableGeometry()
    docked = window.docked_geometry()
    assert docked.width() == min(420, screen.width())
    assert docked.right() == screen.right() - window.SCREEN_MARGIN
    window.setGeometry(40, 50, 400, 600)
    window.close_quietly()
    assert bridge.get_pref(GEOMETRY_PREF) == [40, 50, 400, 600]

    again = CompanionWindow(bridge)
    again.show()
    assert (again.x(), again.y(), again.width(), again.height()) == (40, 50, 400, 600)
    again.close_quietly()


def test_keep_on_top_from_the_pin_and_from_settings(app, bridge):
    bridge.set_pref(ON_TOP_PREF, True)
    window = CompanionWindow(bridge)
    assert window.windowFlags() & Qt.WindowStaysOnTopHint
    assert window.pin_button.isChecked()
    window.pin_button.click()
    assert bridge.get_pref(ON_TOP_PREF) is False
    assert not window.windowFlags() & Qt.WindowStaysOnTopHint
    window.close_quietly()

    from src.app.settings_dialog import SettingsDialog

    class Host:
        prefs = {}
        applied = []

        def _get_preference(self, key, default=None):
            return self.prefs.get(key, default)

        def _set_companion_on_top(self, on):
            self.applied.append(on)

    class Dialog:
        _window = Host()

    card = SettingsDialog._build_companion_card(Dialog())
    from src.app.settings_dialog import PixelToggle
    toggle = card.findChild(PixelToggle)
    toggle.toggled.emit(True)
    assert Host.applied == [True]


def test_companion_colours_come_from_the_theme_palette():
    """No new hex: every colour is a classic one the themes remap."""
    known = set(theme.REMAP[theme.SYNTHWAVE]) | set(theme.REMAP[theme.BORING_CORPORATE])
    folder = Path(__file__).resolve().parents[1] / "src" / "app" / "companion"
    used = set()
    for path in folder.glob("*.py"):
        used |= {c.upper() for c in re.findall(r"#[0-9A-Fa-f]{6}\b", path.read_text())}
        # BU274: colours are theme.PALETTE tokens (imported as _C).
        used |= {getattr(theme.PALETTE, n) for n in re.findall(r"\b_C\.([A-Z0-9_]+)", path.read_text())}
    assert used and used <= known, used - known


# -- main window hooks ------------------------------------------------------------------

def test_main_window_hooks_route_start_and_live_results(app, manager, monkeypatch):
    from src.app.window import MainWindow

    class Host(MainWindow):
        def __init__(self):
            QMainWindow.__init__(self)
            self.session_manager = manager
            self.assistant_service = None
            self._viewing_historical_transcripts = True  # main view shows another session
            self.prefs = {}
            self.started = []
            self.filed = []

        def _get_preference(self, key, default=None):
            return self.prefs.get(key, default)

        def _set_preference(self, key, value):
            self.prefs[key] = value

        def _read_preferences(self):
            return dict(self.prefs)

        def _on_start_session(self, name=None, documents=(), mode=None, transcription_language=None):
            self.started.append((name, documents, mode, transcription_language))
            manager.start_session(name)

        def _new_session_folder_id(self):
            return None

        def _file_new_session(self, folder_id):
            self.filed.append(folder_id)

        def _refresh_session_completer(self):
            pass

    host = Host()
    host._init_companion()
    bridge = host._companion_bridge
    assert host.open_companion_action.text() == "Open companion window"

    assert bridge.start_session()
    assert host.started == [(NAME, (), "live", None)] and host.filed == [None]

    host._on_live_transcription({"text": "Hello", "source": "mic", "session_id": manager.current.id,
                                 "timestamp_start": "2026-12-07T10:00:00"})
    app.processEvents()
    assert [r.text for r in bridge.transcript_records()] == ["Hello"]

    window = host._open_companion()
    assert window.isVisible() and window.windowTitle() == NAME
    host._set_companion_on_top(True)
    assert window.windowFlags() & Qt.WindowStaysOnTopHint and host.prefs[ON_TOP_PREF] is True
    host._close_companion()
    assert not window.isVisible()



def test_header_shows_date_under_title_and_renames_on_double_click(app, window, bridge, manager):
    from datetime import datetime
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from src.app.companion.window import format_session_date

    assert format_session_date(datetime(2026, 12, 7, 13, 55)) == "Mon 7 Dec 2026 · 13:55"
    window.start_button.click()
    assert window.date_label.isVisibleTo(window) and "·" in window.date_label.text()
    QTest.mouseClick(window.title.label, Qt.LeftButton)
    assert window.title.currentWidget() is window.title.label  # one click does nothing
    QTest.mouseDClick(window.title.label, Qt.LeftButton)
    assert window.title.currentWidget() is window.title.edit
