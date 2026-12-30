"""Detect calls that start using the microphone and offer to record (BU202).

The detector polls which apps are using the microphone right now. On Windows
that is the CapabilityAccessManager consent store: an app whose
``LastUsedTimeStop`` is 0 holds the mic. On Linux it is ``pactl list
source-outputs`` (PulseAudio or PipeWire). macOS comes in BU203; there the
backend reports nothing and detection stays quiet.

``MeetingDetector`` is a pure state machine (no Qt, easy to test):
idle -> prompted -> started / ignored -> ended. ``MeetingPrompt`` is the
nonblocking banner, and ``MeetingWatcher`` ties both to a QTimer.
"""
from __future__ import annotations
from . import theme

import os
import sys
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Set

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

PREF_ENABLED = 'meeting_detection_enabled'
PREF_IGNORED = 'meeting_detection_ignored'
PREF_AUTO_START = 'meeting_auto_start'
PREF_AUTO_STOP = 'meeting_auto_stop'

POLL_MS = 3_000
# A call often releases the mic for a moment (mute, device switch); it only
# counts as ended after this many polls in a row without it.
END_AFTER_MISSES = 3

# Executable name fragment -> (app key, name shown to the user).
KNOWN_APPS = (
    ('zoom', 'zoom', 'Zoom'),
    ('ms-teams', 'teams', 'Microsoft Teams'),
    ('msteams', 'teams', 'Microsoft Teams'),
    ('teams', 'teams', 'Microsoft Teams'),
    ('webex', 'webex', 'Webex'),
    ('discord', 'discord', 'Discord'),
    ('slack', 'slack', 'Slack'),
    ('skype', 'skype', 'Skype'),
    ('chrome', 'browser', 'your browser'),
    ('msedge', 'browser', 'your browser'),
    ('firefox', 'browser', 'your browser'),
    ('brave', 'browser', 'your browser'),
    ('opera', 'browser', 'your browser'),
)
APP_NAMES = {key: name for _fragment, key, name in KNOWN_APPS}


def app_for(path: str) -> Optional[str]:
    """The app key for a registry entry or executable path, or None."""
    name = os.path.basename(path.replace('#', '\\').replace('/', '\\').split('\\')[-1]).lower()
    for fragment, key, _name in KNOWN_APPS:
        if fragment in name:
            return key
    return None


def _own_executables() -> Set[str]:
    """Chronicle's own process holds the mic while recording; never prompt for it."""
    return {os.path.basename(p).lower() for p in (sys.executable, sys.argv[0] if sys.argv else '') if p}


# ------------------------------------------------------------------ backends

MIC_STORE = r'Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone'


def windows_mic_users(winreg=None) -> Set[str]:
    """Registry entry names of apps that are using the microphone now."""
    if winreg is None:
        import winreg  # noqa: PLW0621 - Windows only
    users: Set[str] = set()

    def walk(key, depth):
        index = 0
        while True:
            try:
                name = winreg.EnumKey(key, index)
            except OSError:
                return
            index += 1
            try:
                child = winreg.OpenKey(key, name)
            except OSError:
                continue
            try:
                if name == 'NonPackaged' and depth == 0:
                    walk(child, depth + 1)
                    continue
                try:
                    stop, _type = winreg.QueryValueEx(child, 'LastUsedTimeStop')
                    start, _type = winreg.QueryValueEx(child, 'LastUsedTimeStart')
                except OSError:
                    continue
                if stop == 0 and start:
                    users.add(name)
            finally:
                winreg.CloseKey(child)

    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, MIC_STORE)
    except OSError:
        return users
    try:
        walk(root, 0)
    finally:
        winreg.CloseKey(root)
    return users


def parse_pactl_source_outputs(text: str) -> Set[str]:
    """Process binaries of uncorked recording streams in ``pactl list source-outputs``."""
    users: Set[str] = set()
    for block in text.split('Source Output #')[1:]:
        props = {}
        for line in block.splitlines():
            key, sep, value = line.strip().partition(' = ')
            if sep:
                props[key] = value.strip().strip('"')
        if props.get('pulse.corked') == 'true':
            continue
        binary = props.get('application.process.binary') or props.get('application.name')
        if binary:
            users.add(binary)
    return users


def linux_mic_users(run=None) -> Set[str]:
    """Apps recording from a microphone now (PulseAudio or PipeWire's pulse layer)."""
    import subprocess
    run = run or subprocess.run
    try:
        result = run(['pactl', 'list', 'source-outputs'], capture_output=True,
                     text=True, timeout=1, env={**os.environ, 'LC_ALL': 'C'})
    except (OSError, subprocess.SubprocessError):
        return set()
    return parse_pactl_source_outputs(result.stdout or '')


def default_backend() -> Callable[[], Set[str]]:
    if sys.platform == 'win32':
        return windows_mic_users
    if sys.platform.startswith('linux'):
        return linux_mic_users
    return lambda: set()  # BU203: macOS


def active_apps(entries: Iterable[str], ignored: Iterable[str] = ()) -> Set[str]:
    """Known call apps among the mic users, minus Chronicle and ignored apps."""
    own = _own_executables()
    ignored = set(ignored)
    apps = set()
    for entry in entries:
        base = entry.replace('#', '\\').split('\\')[-1].lower()
        if base in own:
            continue
        key = app_for(entry)
        if key and key not in ignored:
            apps.add(key)
    return apps


# ------------------------------------------------------------ state machine

IDLE, PROMPTED, STARTED, IGNORED = 'idle', 'prompted', 'started', 'ignored'


@dataclass
class MeetingDetector:
    """Feed it the active call apps on each poll; it says what to show.

    ``poll`` returns one of: None, ('detected', app), ('ended', app),
    ('gone', app) (the call ended before the user answered the prompt).
    """
    state: str = IDLE
    app: Optional[str] = None
    misses: int = 0
    seen: Set[str] = field(default_factory=set)

    def poll(self, apps: Set[str]):
        if self.state == IDLE:
            fresh = sorted(apps - self.seen)
            self.seen &= apps          # forget apps that let go of the mic
            if fresh:
                self.state, self.app, self.misses = PROMPTED, fresh[0], 0
                self.seen.add(fresh[0])
                return ('detected', self.app)
            return None
        if self.app in apps:
            self.misses = 0
            return None
        self.misses += 1
        if self.misses < END_AFTER_MISSES:
            return None
        app, state = self.app, self.state
        self.reset()
        if state == STARTED:
            return ('ended', app)
        if state == PROMPTED:
            return ('gone', app)
        return None

    def started(self):
        if self.state == PROMPTED:
            self.state = STARTED

    def ignore(self):
        """"Not now": stay quiet until this call ends."""
        if self.state == PROMPTED:
            self.state = IGNORED

    def reset(self):
        self.seen.discard(self.app) if self.app else None
        self.state, self.app, self.misses = IDLE, None, 0


# ----------------------------------------------------------------- the UI

class MeetingPrompt(QFrame):
    """Small floating card in the window's bottom-right corner:
    "Meeting detected — Start recording?" and, when the call ends,
    "Stop recording?". It never blocks the window."""

    start_clicked = Signal()
    not_now_clicked = Signal()
    never_clicked = Signal()
    stop_clicked = Signal()

    WIDTH = 340
    MARGIN = 20

    def __init__(self, parent=None):
        super().__init__(parent)
        from . import theme
        self.setObjectName('MeetingPrompt')
        self.setAccessibleName('Meeting detected')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(self.WIDTH)
        self.setStyleSheet(
            f"QFrame#MeetingPrompt {{ background: {theme.semantic('surface')};"
            f" border: 1px solid {theme.semantic('workspace_edge')}; border-radius: {theme.RADIUS['card']}px; }}"
            f" QLabel {{ background: transparent; border: none; color: {theme.semantic('text')}; }}")
        from .ui_kit import apply_shadow
        apply_shadow(self)  # BU278: floating card, soft token shadow
        box = QVBoxLayout(self)
        box.setContentsMargins(16, theme.px('md', 14), 16, theme.px('md', 14))
        box.setSpacing(theme.px('sm', 10))
        self.title = QLabel()
        self.title.setTextFormat(Qt.PlainText)
        title_font = self.title.font()
        title_font.setBold(True)
        self.title.setFont(title_font)
        box.addWidget(self.title)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        box.addWidget(self.message)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.start_button = QPushButton('Start recording')
        self.start_button.setDefault(True)
        self.start_button.clicked.connect(self._emit(self.start_clicked))
        self.stop_button = QPushButton('Stop recording')
        self.stop_button.clicked.connect(self._emit(self.stop_clicked))
        self.not_now_button = QPushButton('Not now')
        self.not_now_button.clicked.connect(self._emit(self.not_now_clicked))
        self.never_button = QPushButton('Never for this app')
        self.never_button.setFlat(True)
        self.never_button.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; padding: 2px 0;"
            f" color: {theme.semantic('secondary')}; text-decoration: underline; }}")
        self.never_button.setToolTip('Stop offering to record calls from this app. '
                                     'Undo in Settings → Calendar → Meeting detection.')
        self.never_button.clicked.connect(self._emit(self.never_clicked))
        # BU278: one primary action (teal pill); "Not now" is a quiet ghost button.
        from .ui_kit import ghost_button_qss, primary_button_qss
        for button in (self.start_button, self.stop_button):
            button.setObjectName('PrimaryButton')
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(primary_button_qss())
        self.not_now_button.setObjectName('GhostButton')
        self.not_now_button.setCursor(Qt.PointingHandCursor)
        self.not_now_button.setStyleSheet(ghost_button_qss())
        for button in (self.start_button, self.stop_button, self.not_now_button):
            row.addWidget(button)
        row.addStretch(1)
        box.addLayout(row)
        box.addWidget(self.never_button, 0, Qt.AlignLeft)
        if parent is not None:
            parent.installEventFilter(self)
        self.hide()

    def eventFilter(self, watched, event):
        if watched is self.parent() and event.type() == QEvent.Resize and self.isVisible():
            self._place()
        return False

    def _place(self):
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        self.move(parent.width() - self.width() - self.MARGIN,
                  parent.height() - self.height() - self.MARGIN)
        self.raise_()

    def _emit(self, signal):
        def handler():
            self.hide()
            signal.emit()
        return handler

    def ask_start(self, app: str, event_title: str = ''):
        name = APP_NAMES.get(app, app)
        self.title.setText('Meeting detected')
        text = f'“{event_title}” in {name}.' if event_title else f'A call started in {name}.'
        self.message.setText(text + ' Start recording?')
        self._show_buttons(start=True)

    def ask_stop(self, app: str):
        self.title.setText('Call ended')
        self.message.setText(f'The call in {APP_NAMES.get(app, app)} ended. Stop recording?')
        self.not_now_button.setText('Keep recording')
        self._show_buttons(start=False)

    def _show_buttons(self, start: bool):
        if start:
            self.not_now_button.setText('Not now')
        self.start_button.setVisible(start)
        self.never_button.setVisible(start)
        self.stop_button.setVisible(not start)
        appearing = self.isHidden()
        self.show()
        self._place()
        if appearing:
            from .ui_kit import fade_in
            fade_in(self)  # 200 ms slide-up; nothing under reduced motion


class MeetingWatcher(QObject):
    """Polls the backend and drives the prompt through host callbacks.

    ``host`` provides: ``_read_preferences()``, ``_set_preference(key, v)``,
    ``_meeting_is_recording()``, ``_meeting_start(app)`` -> bool,
    ``_meeting_stop()`` and ``_meeting_event_title()`` -> str.
    """

    def __init__(self, host, prompt: MeetingPrompt, backend=None, parent=None):
        super().__init__(parent)
        self.host = host
        self.prompt = prompt
        self.backend = backend or default_backend()
        self.detector = MeetingDetector()
        prompt.start_clicked.connect(self.start)
        prompt.not_now_clicked.connect(self._not_now)
        prompt.never_clicked.connect(self._never)
        prompt.stop_clicked.connect(self.host._meeting_stop)
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def _prefs(self) -> Dict:
        return self.host._read_preferences() or {}

    def tick(self):
        prefs = self._prefs()
        if not prefs.get(PREF_ENABLED, True):
            if self.detector.state != IDLE:
                self.detector.reset()
                self.prompt.hide()
            return
        try:
            entries = self.backend()
        except Exception:  # noqa: BLE001 - detection never breaks the app
            return
        event = self.detector.poll(active_apps(entries, prefs.get(PREF_IGNORED, [])))
        if event is None:
            return
        kind, app = event
        if kind == 'detected':
            if self.host._meeting_is_recording():
                self.detector.ignore()   # already recording: nothing to offer
            elif prefs.get(PREF_AUTO_START, False):
                self.start()
            else:
                self.prompt.ask_start(app, self.host._meeting_event_title())
        elif kind == 'gone':
            self.prompt.hide()
        elif kind == 'ended' and self.host._meeting_is_recording():
            if prefs.get(PREF_AUTO_STOP, False):
                self.host._meeting_stop()
            else:
                self.prompt.ask_stop(app)

    def start(self):
        app = self.detector.app
        if app and self.host._meeting_start(app):
            self.detector.started()
        else:
            self.detector.ignore()

    def _not_now(self):
        self.detector.ignore()

    def _never(self):
        app = self.detector.app
        if app:
            ignored: List[str] = list(self._prefs().get(PREF_IGNORED, []))
            if app not in ignored:
                ignored.append(app)
                self.host._set_preference(PREF_IGNORED, ignored)
        self.detector.ignore()
