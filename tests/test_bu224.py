"""Companion-first launch, handoff and close behavior."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QSystemTrayIcon

from src import main
from src.app import pixel_widgets, setup_wizard, window as window_module
from src.app.companion.window import SESSION_START_WINDOW_PREF, STARTUP_WINDOW_PREF
from src.app.session import Session
from src.app.settings_dialog import SettingsDialog
from src.storage.database import Database
from test_bu223 import FakeSessionManager


class RecordingManager(FakeSessionManager):
    @property
    def current_session(self):
        return self.current

    def is_light_queued(self, _session_id):
        return False

    def is_source_muted(self, _source):
        return False

    def cloud_transcription_providers(self):
        return []

    def close(self):
        pass


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def host(app, monkeypatch):
    db = Database(":memory:")
    db.connect()
    manager = RecordingManager(db)
    prefs = {}

    def init_session_manager(window, _sessions_path):
        window.session_manager = manager
        window._selected_session_id = None
        window._active_session_id = None
        window._search_input_shows_session = False

    monkeypatch.setattr(window_module.MainWindow, "_init_session_manager", init_session_manager)
    monkeypatch.setattr(window_module.MainWindow, "_read_preferences", lambda _self: prefs.copy())
    monkeypatch.setattr(window_module.MainWindow, "_update_preferences",
                        lambda _self, changes: prefs.update(changes))
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: False)
    monkeypatch.setattr(QMessageBox, "critical", lambda _parent, _title, message: pytest.fail(message))
    window = window_module.MainWindow()
    yield window
    if manager.get_active_session() is not None:
        manager.stop_session()
        window._sync_companion()
    window._close_companion()
    window.close()
    window.deleteLater()
    app.processEvents()
    db.disconnect()


@pytest.mark.parametrize("preference", [None, "main"])
def test_launch_uses_preference_after_setup(app, host, monkeypatch, preference):
    assert not host.isVisible()
    if preference:
        host._set_preference(STARTUP_WINDOW_PREF, preference)
    for name in ("setup_logging", "_configure_models", "hold_app_mutex", "activate_saved_theme"):
        monkeypatch.setattr(main, name, lambda: None)
    monkeypatch.setattr(main.CrashReporter, "install", lambda _reporter: None)
    monkeypatch.setattr(main, "notify_running_instance", lambda _name: False)
    monkeypatch.setattr(main, "start_instance_server",
                        lambda _name, _callback: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(pixel_widgets, "install_pixel_window_chrome", lambda _app: None)
    monkeypatch.setattr(setup_wizard, "run_if_needed", lambda **_kwargs: not host.isVisible())
    monkeypatch.setattr(window_module, "MainWindow", lambda: host)

    def check_windows():
        app.processEvents()
        assert host.isVisible() == (preference == "main")
        if preference == "main":
            assert host.isMaximized()
            assert host._companion_window is None
        else:
            assert host._companion_window.isVisible()
            assert host._companion_window.start_button.text() == "Start"
        return 0

    monkeypatch.setattr(app, "exec", check_windows)
    assert main.main([]) == 0


@pytest.mark.parametrize("keep_main", [False, True])
def test_start_from_main_and_home(app, host, keep_main):
    host._raise_main_window()
    if keep_main:
        host._set_preference(SESSION_START_WINDOW_PREF, "main")
    host._on_start_session("Main window meeting")
    app.processEvents()

    companion = host._companion_window
    assert companion.isVisible()
    assert host.isVisible() == keep_main
    assert QApplication.activeWindow() is (host if keep_main else companion)
    session = host.session_manager.get_active_session()
    assert session.status == Session.STATUS_ACTIVE
    assert companion.view("notes").session_id == session.id

    companion.home_button.click()
    app.processEvents()
    assert host.isVisible() and companion.isVisible()
    assert host.session_manager.get_active_session() is session


def test_detach_stop_and_start_again(app, host):
    host._show_startup_window()
    companion = host._companion_window
    companion.start_button.click()
    app.processEvents()
    session_id = host.session_manager.get_active_session().id
    host._on_live_transcription({"session_id": session_id, "source": "mic",
                                 "text": "Retain this transcript."})
    app.processEvents()

    companion.home_button.click()
    host.detach_assistant_button.click()
    assert companion.current_view_name() == "chat"
    host.detach_transcription_button.click()
    assert companion.current_view_name() == "transcript"
    assert not hasattr(host, "_detached_window") and host._detached_assistant_window is None

    companion.start_button.click()
    assert companion.isVisible() and companion.start_button.text() == "Start"
    assert not companion.bridge.is_live()
    assert companion.view("notes").session_id == session_id
    assert companion.show_view("transcript")
    assert [r.text for r in companion.bridge.transcript_records()] == ["Retain this transcript."]

    companion.start_button.click()
    app.processEvents()
    assert companion.current_view_name() == "notes"
    assert companion.view("notes").session_id != session_id
    assert companion.bridge.transcript_records() == []


def test_capture_shortcut_works_with_main_hidden(app, host, monkeypatch):
    calls = []
    monkeypatch.setattr(host._capture_hotkey, "register", lambda _spec: False)
    monkeypatch.setattr(host, "_on_take_screenshot", lambda: calls.append("capture"))
    host._show_startup_window()
    companion = host._companion_window
    companion.start_button.click()
    app.processEvents()
    assert not host.isVisible()
    shortcut = host._capture_hotkey_fallback.shortcut()[0]
    QTest.keyClick(companion, shortcut.key(), shortcut.keyboardModifiers())
    assert calls == ["capture"]


def test_tray_start_uses_the_same_handoff(app, host, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    tray = host._init_chronicle_tray()
    actions = {action.text(): action for action in tray.contextMenu().actions()}
    actions["Open Chronicle"].trigger()
    actions["Start session"].trigger()
    app.processEvents()
    assert host._companion_window.isVisible() and not host.isVisible()
    assert host._companion_bridge.is_live()


def test_general_controls_save_both_window_preferences(host):
    dialog = SimpleNamespace(_window=host)
    card = SettingsDialog._build_companion_card(dialog)
    controls = {control.accessibleName(): control for control in card.findChildren(QComboBox)}
    for name, key in (("When Chronicle opens", STARTUP_WINDOW_PREF),
                      ("When a session starts", SESSION_START_WINDOW_PREF)):
        control = controls[name]
        assert control.currentData() == "companion"
        control.setCurrentIndex(1)
        assert host._get_preference(key) == "main"


def test_close_live_without_tray_keeps_a_window_and_recording(app, host, monkeypatch):
    host._show_startup_window()
    companion = host._companion_window
    companion.start_button.click()
    app.processEvents()
    monkeypatch.setattr(QMessageBox, "exec", lambda _box: QMessageBox.Rejected)

    companion.close()
    app.processEvents()
    assert not companion.isVisible()
    assert host.isVisible()
    assert host._companion_bridge.is_live()


@pytest.mark.parametrize("destination", ["main", "tray", None])
def test_close_idle_uses_remaining_window_or_tray(app, host, monkeypatch, destination):
    quits = []
    monkeypatch.setattr(host, "_quit_chronicle", lambda: quits.append(True))
    if destination == "tray":
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
        tray = host._init_chronicle_tray()
        assert tray.isVisible()
        tray.contextMenu().actions()[0].trigger()
        assert host.isVisible()
        host.hide()

    host._show_startup_window()
    companion = host._companion_window
    if destination == "main":
        companion.home_button.click()
    companion.close()
    app.processEvents()
    assert not companion.isVisible()
    assert quits == ([True] if destination is None else [])
