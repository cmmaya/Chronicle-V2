"""BU202: detect calls using the microphone and offer to record."""
import pytest

from src.app import meeting_detector as md
from src.app.meeting_detector import MeetingDetector, active_apps, app_for
from test_bu224 import app, host  # noqa: F401


# ---------------------------------------------------------------- matching

@pytest.mark.parametrize('entry,key', [
    ('C:#Users#me#AppData#Roaming#Zoom#bin#Zoom.exe', 'zoom'),
    ('MSTeams_8wekyb3d8bbwe', 'teams'),
    ('C:#Program Files#Google#Chrome#Application#chrome.exe', 'browser'),
    ('C:#Program Files#Notepad#notepad.exe', None),
])
def test_app_for(entry, key):
    assert app_for(entry) == key


def test_active_apps_skips_ignored_and_unknown():
    entries = {'C:#x#Zoom.exe', 'C:#x#Discord.exe', 'C:#x#audacity.exe'}
    assert active_apps(entries, ignored=['discord']) == {'zoom'}


def test_active_apps_skips_chronicle_itself(monkeypatch):
    monkeypatch.setattr(md, '_own_executables', lambda: {'chrome.exe'})
    assert active_apps({'C:#x#chrome.exe'}) == set()


# ------------------------------------------------------------ state machine

def ended(detector, misses=md.END_AFTER_MISSES):
    result = None
    for _ in range(misses):
        result = detector.poll(set())
    return result


def test_detected_prompt_started_ended():
    d = MeetingDetector()
    assert d.poll(set()) is None
    assert d.poll({'zoom'}) == ('detected', 'zoom')
    assert d.poll({'zoom'}) is None          # no second prompt
    d.started()
    assert d.poll(set()) is None             # a brief mic release is not the end
    assert d.poll({'zoom'}) is None
    assert ended(d) == ('ended', 'zoom')
    assert d.state == md.IDLE


def test_ignored_call_stays_quiet_then_new_call_prompts_again():
    d = MeetingDetector()
    d.poll({'teams'})
    d.ignore()
    assert d.poll({'teams'}) is None
    assert ended(d) is None
    assert d.poll({'teams'}) == ('detected', 'teams')


def test_unanswered_prompt_disappears_when_call_ends():
    d = MeetingDetector()
    d.poll({'zoom'})
    assert ended(d) == ('gone', 'zoom')


def test_windows_backend_reads_running_apps():
    class FakeReg:
        HKEY_CURRENT_USER = 'HKCU'
        tree = {
            'root': ['NonPackaged', 'MSTeams_8wekyb3d8bbwe'],
            'NonPackaged': ['C:#x#Zoom.exe', 'C:#x#chrome.exe'],
        }
        values = {
            'MSTeams_8wekyb3d8bbwe': (5, 0),
            'C:#x#Zoom.exe': (5, 9),   # stopped
            'C:#x#chrome.exe': (5, 0),
        }

        def OpenKey(self, key, name):
            return 'root' if key == 'HKCU' else name

        def EnumKey(self, key, index):
            children = self.tree.get(key, [])
            if index >= len(children):
                raise OSError
            return children[index]

        def QueryValueEx(self, key, name):
            if key not in self.values:
                raise OSError
            start, stop = self.values[key]
            return (stop if name == 'LastUsedTimeStop' else start), 11

        def CloseKey(self, key):
            pass

    assert md.windows_mic_users(FakeReg()) == {'MSTeams_8wekyb3d8bbwe', 'C:#x#chrome.exe'}


PACTL = """Source Output #7301
	Driver: protocol-native.c
	Properties:
		application.name = "Microsoft Edge input"
		application.process.binary = "msedge"
		pulse.corked = "false"
Source Output #7302
	Properties:
		application.process.binary = "zoom"
		pulse.corked = "true"
"""


def test_linux_backend_parses_pactl():
    assert md.parse_pactl_source_outputs(PACTL) == {'msedge'}
    assert active_apps(md.parse_pactl_source_outputs(PACTL)) == {'browser'}


def test_linux_backend_survives_missing_pactl():
    def boom(*_a, **_k):
        raise FileNotFoundError
    assert md.linux_mic_users(boom) == set()


# ------------------------------------------------------------------ watcher

class FakeHost:
    def __init__(self, **prefs):
        self.prefs = {md.PREF_ENABLED: True, **prefs}
        self.recording = False
        self.calls = []

    def _read_preferences(self):
        return self.prefs

    def _set_preference(self, key, value):
        self.prefs[key] = value

    def _meeting_is_recording(self):
        return self.recording

    def _meeting_event_title(self):
        return 'Weekly sync'

    def _meeting_start(self, app):
        self.calls.append(('start', app))
        self.recording = True
        return True

    def _meeting_stop(self):
        self.calls.append(('stop',))
        self.recording = False


def make_watcher(host_obj, apps):
    prompt = md.MeetingPrompt()
    watcher = md.MeetingWatcher(host_obj, prompt, backend=lambda: set(apps))
    watcher.timer.stop()
    return watcher, prompt


def test_watcher_never_records_without_a_click(app):
    h = FakeHost()
    apps = {'C:#x#Zoom.exe'}
    watcher, prompt = make_watcher(h, apps)
    watcher.tick()
    assert not prompt.isHidden() and 'Weekly sync' in prompt.message.text()
    assert h.calls == []
    prompt.start_button.click()
    assert h.calls == [('start', 'zoom')] and prompt.isHidden()
    apps.clear()
    for _ in range(md.END_AFTER_MISSES):
        watcher.tick()
    assert 'Stop recording' in prompt.message.text() and not prompt.isHidden()
    prompt.stop_button.click()
    assert h.calls[-1] == ('stop',)


def test_watcher_auto_start_and_auto_stop(app):
    h = FakeHost(**{md.PREF_AUTO_START: True, md.PREF_AUTO_STOP: True})
    apps = {'C:#x#Zoom.exe'}
    watcher, prompt = make_watcher(h, apps)
    watcher.tick()
    assert h.calls == [('start', 'zoom')] and prompt.isHidden()
    apps.clear()
    for _ in range(md.END_AFTER_MISSES):
        watcher.tick()
    assert h.calls[-1] == ('stop',)


def test_watcher_never_for_this_app_and_disabled(app):
    h = FakeHost()
    watcher, prompt = make_watcher(h, {'C:#x#Discord.exe'})
    watcher.tick()
    prompt.never_button.click()
    assert h.prefs[md.PREF_IGNORED] == ['discord']
    watcher.detector.reset()
    watcher.tick()
    assert prompt.isHidden()
    h.prefs[md.PREF_ENABLED] = False
    watcher2, prompt2 = make_watcher(h, {'C:#x#Zoom.exe'})
    watcher2.tick()
    assert prompt2.isHidden()


def test_watcher_quiet_while_already_recording(app):
    h = FakeHost()
    h.recording = True
    watcher, prompt = make_watcher(h, {'C:#x#Zoom.exe'})
    watcher.tick()
    assert prompt.isHidden() and h.calls == []


# --------------------------------------------------------------- the window

def test_window_has_prompt_and_names_calls(host, monkeypatch):
    assert host.meeting_prompt.isHidden()
    started = {}
    monkeypatch.setattr(host, '_running_calendar_item', lambda: None)
    monkeypatch.setattr(host, '_on_start_session',
                        lambda name, **kw: started.setdefault('name', name) or True)
    assert host._meeting_start('zoom')
    assert started['name'] == 'Zoom call'


def test_settings_card(host):
    from src.app import settings_dialog as sd
    dialog = sd.SettingsDialog(host)
    dialog.select_page('Calendar')
    checks = dialog.meeting_checks
    assert checks[md.PREF_ENABLED].isChecked()
    assert not checks[md.PREF_AUTO_START].isChecked()
    assert not checks[md.PREF_AUTO_STOP].isChecked()
    dialog.close()
