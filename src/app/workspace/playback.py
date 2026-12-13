"""Playback controls for the focused session Transcript."""

from datetime import datetime
from functools import partial
from html import escape
from urllib.parse import quote

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, QUrl, QUrlQuery
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from ...audio.playback import (
    SPEED_HELP, SPEEDS, UNREADABLE_AUDIO, PlaybackError, load_timeline,
    playback_speed, play_timeline,
)


def fill_speeds(combo, selected):
    for speed in SPEEDS:
        combo.addItem(f"{speed:g}×", speed)
    combo.setCurrentIndex(combo.findData(playback_speed(selected)))
    combo.setAccessibleName("Playback speed")
    combo.setToolTip(SPEED_HELP)


def transcript_html(rows, *, has_recording):
    """Render explicit playback links. External links and text citations are separate."""
    paragraphs = []
    for row in rows:
        timestamp = row.get("timestamp")
        time = datetime.fromtimestamp(timestamp).strftime("%H:%M:%S") if timestamp else ""
        if time and has_recording:
            chunk = quote(row.get("audio_file") or "", safe="")
            time = f'<a href="playback:{float(timestamp)}?chunk={chunk}" title="Play from {time}">▶ {time}</a>'
        speaker = escape(str(row.get("speaker_name") or row.get("speaker") or ""))
        text = escape(row.get("text") or "").replace("\n", "<br>")
        paragraphs.append(f"<p>{time} {speaker} {text}</p>")
    return "".join(paragraphs)


def _time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


class SessionPlayback(QWidget):
    POLL_MS = 45

    def __init__(self, worker, session_path, speed, parent=None):
        super().__init__(parent)
        self._worker = worker
        self._session_path = session_path
        self._timeline = None
        self._job = None
        self._loading = False
        self._failure = ""
        self._blocked = None
        self._position = 0.0
        self._poll = QTimer(self, interval=self.POLL_MS)
        self._poll.timeout.connect(self._update)

        self.play = QPushButton("Play")
        self.play.clicked.connect(self._toggle)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setAccessibleName("Playback position")
        self.seek.setTracking(False)
        self.seek.setSingleStep(5000)
        self.seek.setPageStep(15000)
        self.seek.valueChanged.connect(self._slider_seek)
        self.seek.sliderMoved.connect(self._show_position)
        self.time = QLabel()
        self.speed = QComboBox()
        fill_speeds(self.speed, speed)
        self.speed.currentIndexChanged.connect(self._speed_changed)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Playback status")

        controls = QHBoxLayout()
        controls.addWidget(self.play)
        controls.addWidget(self.seek, 1)
        controls.addWidget(self.time)
        controls.addWidget(self.speed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self.status)
        self._render()

    def showEvent(self, event):
        super().showEvent(event)
        if self._blocked is None:
            self._load()

    def hideEvent(self, event):
        self.cancel()
        super().hideEvent(event)

    def cancel(self):
        if self._job is not None:
            self._job.cancelled.set()
            if not self._loading:
                self._position = self._job.position
            self._job = None
        self._poll.stop()
        self._loading = False
        self._render()

    def set_availability(self, row, recording):
        if row is None:
            blocked = "This session is no longer available. Choose a session with saved audio."
        elif row.get("origin") == "text":
            blocked = "This session contains an imported transcript. Import an audio recording from Sessions to listen."
        elif row.get("audio_removed_at"):
            blocked = "This session’s audio was removed to save space. Restore it from a backup or import a copy."
        elif recording:
            blocked = "Stop the current recording to play saved session audio."
        elif row.get("status") == "prepared":
            blocked = "This session has no recording yet. Start recording from the overview."
        else:
            blocked = None
        if blocked == self._blocked:
            return
        self.cancel()
        self._blocked = blocked
        self._timeline = None
        self._failure = ""
        if blocked is None and self.isVisible():
            self._load()
        self._render()

    def set_default_speed(self, value):
        self.speed.setCurrentIndex(self.speed.findData(playback_speed(value)))

    def _load(self):
        self.cancel()
        self._loading = True
        self._timeline = None
        self._failure = ""
        session_path = self._session_path
        self._job = self._worker.submit(lambda job: load_timeline(session_path(), job.cancelled))
        self._poll.start()
        self._render()

    def _toggle(self):
        if self._blocked or self._loading:
            return
        if self._job is not None:
            self.cancel()
            self._render()
        elif self._timeline is None:
            self._load()
        else:
            position = self._position if self._position < self._timeline.duration else 0
            self._start(position)

    def activate_link(self, url):
        if url.scheme() == "playback" and self._timeline and self.isVisible() and not self._blocked:
            key = QUrlQuery(url).queryItemValue("chunk", QUrl.ComponentFormattingOption.FullyDecoded)
            self._start(self._timeline.seek_timestamp(float(url.path()), key))

    def _slider_seek(self, milliseconds):
        self._position = milliseconds / 1000
        if self._job is not None and not self._loading:
            self._start(self._position)
        else:
            self._show_position(milliseconds)

    def _speed_changed(self):
        if self._job is not None and not self._loading:
            self._start(self._job.position)

    def _start(self, position):
        self.cancel()
        self._position = position
        self._failure = ""
        if position < self._timeline.duration:
            self._job = self._worker.submit(
                partial(play_timeline, self._timeline, speed=self.speed.currentData()), position)
            self._poll.start()
        self._render()

    def _update(self):
        job = self._job
        if job is None:
            return
        if not self._loading:
            self._position = job.position
        if job.result.done():
            try:
                result = job.result.result()
                if self._loading:
                    self._timeline = result
                    if result is not None:
                        self._position = min(self._position, result.duration)
            except PlaybackError as error:
                self._failure = str(error)
                if self._failure == UNREADABLE_AUDIO:
                    self._timeline = None
            except Exception:
                self._failure = UNREADABLE_AUDIO
            finally:
                self._job = None
                self._loading = False
                self._poll.stop()
        self._render()

    def _show_position(self, milliseconds):
        if self._timeline is not None:
            self.time.setText(f"{_time(milliseconds / 1000)} / {_time(self._timeline.duration)}")
        else:
            self.time.clear()

    def _render(self):
        available = self._timeline is not None and self._blocked is None
        playing = self._job is not None and not self._loading
        self.play.setText("Pause" if playing else "Retry" if self._failure and not available else "Play")
        self.play.setEnabled(self._blocked is None and not self._loading and (available or bool(self._failure)))
        self.seek.setEnabled(available)
        self.speed.setEnabled(available)
        with QSignalBlocker(self.seek):
            self.seek.setMaximum(round(self._timeline.duration * 1000) if available else 0)
            if not self.seek.isSliderDown():
                self.seek.setValue(round(self._position * 1000))
                self._show_position(self.seek.value())
        message = self._blocked or self._failure or ("Checking saved audio…" if self._loading else "")
        self.status.setText(message)
        self.status.setVisible(bool(message))
