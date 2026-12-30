"""BU237 - the old detached Transcriptions window is gone; the companion does
its job. Live answers and question spotting take their model from Settings >
AI > Live answers ("Default" = the main model), and "Only questions aimed at
me" lives in Settings.
"""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QTabWidget, QWidget

from src import config
from src.app import window as window_module
from src.app.window import MainWindow
from tests.detached_harness import DetachedHarness, app
from tests.test_bu186 import _isolated, keyring, dialog  # noqa: F401 - fixtures

_app = app()


# --- the window is gone -------------------------------------------------------

def test_no_transcripts_window_code_is_left():
    assert not hasattr(window_module, "DetachedTranscriptsDialog")
    for name in ("_on_detach_transcription", "_on_close_detached_window",
                 "_show_live_qa_menu", "_ensure_question_detector",
                 "_add_transcription_to_detached", "_build_detached_answers_column"):
        assert not hasattr(MainWindow, name), name


def test_live_qa_config_has_no_model_or_window_lists():
    for key in ("detector_model", "answer_model", "detector_models", "answer_models",
                "window_chunks", "window_chunks_range", "answer_mode", "answer_modes"):
        assert key not in config.LIVE_QA, key
    for key in ("answer_max_tokens", "detector_max_tokens", "answer_reasoning_effort",
                "min_confidence"):
        assert key in config.LIVE_QA, key


# --- Notes never open the old window -----------------------------------------

class _Notes(QWidget):
    def __init__(self):
        super().__init__()
        self.focused = 0

    def set_session(self, _session_id):
        pass

    def focus_editor(self):
        self.focused += 1


class _NotesHarness(DetachedHarness):
    def __init__(self, full_size):
        super().__init__()
        self._full = full_size
        self._selected_session_id = 7
        self._notepad = _Notes()
        self._notes_dialog = None
        self._notes_tabs = QTabWidget()
        self._notes_button = QWidget()

    def _is_full_size(self):
        return self._full

    def _get_preference(self, key, default=None):
        return default


def test_small_main_window_opens_notes_in_their_own_window():
    h = _NotesHarness(full_size=False)
    h._open_notes()
    assert h._notes_dialog is not None
    assert h._notepad.parentWidget() is h._notes_dialog
    assert h._notes_tabs.indexOf(h._notepad) < 0
    assert h._notepad.focused == 1
    h._notes_dialog.close()


def test_full_size_main_window_keeps_the_notes_tab():
    h = _NotesHarness(full_size=True)
    h._open_notes()
    assert h._notes_tabs.indexOf(h._notepad) >= 0
    assert h._notes_dialog is None


# --- models come from Settings > AI > Live answers ----------------------------

def _bridge(prefs=None):
    prefs = dict(prefs or {})
    return SimpleNamespace(get_pref=lambda key, default=None: prefs.get(key, default))


KEY = "sk-test-not-a-real-key-1234"


def test_companion_detector_defaults_to_the_main_model(monkeypatch, keyring):
    from src.app.companion import auto_answer
    keyring.set_password("Chronicle", "openrouter", KEY)
    monkeypatch.setattr(config, "_selected_model", "main/model")
    # A leftover choice from the old window's menu no longer counts.
    detector = auto_answer._default_detector(lambda _c: None,
                                             _bridge({"live_qa_detector_model": "old/menu"}))
    assert detector.detector_model == "main/model"


def test_companion_detector_follows_the_live_answers_choice(monkeypatch, keyring):
    from src.app.companion import auto_answer
    keyring.set_password("Chronicle", "openrouter", KEY)
    monkeypatch.setitem(config.TASK_MODELS, "live_detector", "picked/model")
    detector = auto_answer._default_detector(lambda _c: None, _bridge())
    assert detector.detector_model == "picked/model"


def test_companion_answer_ignores_the_old_menu_model(monkeypatch):
    from src.app.companion import auto_answer
    seen = {}

    class FakeThread:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(window_module, "AssistantQueryThread", FakeThread)
    auto_answer._default_answer_thread(
        SimpleNamespace(get_pref=_bridge({"live_qa_answer_model": "old/menu"}).get_pref,
                        assistant_service=object()),
        "What is due Friday?", "concise_helper", 3)
    assert seen["model"] is None and seen["task"] == "live_answer"


# --- Settings: Only questions aimed at me ------------------------------------

def test_directed_only_switch_is_in_settings(dialog):
    toggle = dialog.directed_only_toggle
    assert not toggle.isChecked()
    toggle.toggle()  # what a click does
    assert dialog._window._prefs["live_qa_directed_only"] is True


def test_directed_only_switch_keeps_the_saved_value(keyring):
    from unittest import mock
    from src.app import settings_dialog as sd
    from tests.test_bu186 import Harness
    win = Harness({"live_qa_directed_only": True})
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dlg = sd.SettingsDialog(win)
    assert dlg.directed_only_toggle.isChecked()
    dlg.deleteLater()
    win.deleteLater()
