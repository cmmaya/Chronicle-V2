"""Shared playback controls for the docked and focused Transcript views."""

from datetime import datetime
from functools import partial
from html import escape
from urllib.parse import quote

from PySide6.QtCore import QEvent, QPointF, QRectF, QSignalBlocker, Signal, Qt, QTimer, QUrl, QUrlQuery
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from .. import theme

from ...audio.playback import (
    SPEED_HELP, SPEEDS, UNREADABLE_AUDIO, PlaybackError, load_recording,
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



_PIXEL_COLORS = {
    "canvas": "#071D52", "surface": "#0B2A6B", "border": "#254D9C",
    "control_border": "#8EA7D8", "focus": "#6FD3FF", "text": "#FFF0BF",
    "muted": "#BFD2FF", "action": "#FFE9A8", "on_action": "#071846",
    "hover": "#315DB1", "disabled_text": "#BFD2FF",
}


def _color(role):
    return theme.hex(_PIXEL_COLORS[role]) if theme.is_pixel() else theme.semantic(role)


class WaveformSlider(QSlider):
    """An accessible slider with real waveform peaks as its track."""

    SIDE = 9

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.peaks = ()
        self.setMinimumHeight(39)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Seek through the saved audio. Use the arrow keys to move five seconds.")
        self.sliderMoved.connect(self.update)
        self.valueChanged.connect(self.update)

    def set_peaks(self, peaks):
        if self.peaks != peaks:
            self.peaks = peaks
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(_color("canvas")))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        center = self.height() / 2
        span = max(1, self.width() - 2 * self.SIDE)
        maximum = self.maximum()
        progress = self.sliderPosition() / maximum if maximum else 0
        marker = self.SIDE + progress * span
        played, queued = QColor(_color("focus")), QColor(_color("control_border"))
        if self.peaks:
            bars = min(len(self.peaks), max(1, int(span / 3.5)))
            for i in range(bars):
                peak = max(self.peaks[i * len(self.peaks) // bars:(i + 1) * len(self.peaks) // bars])
                x = self.SIDE + (i + 0.5) * span / bars
                # Square root gives quieter speech visible height without hiding silence.
                half = max(0.65, peak ** 0.5 * (center - 6))
                painter.setBrush(played if x <= marker else queued)
                painter.drawRoundedRect(QRectF(x - 0.9, center - half, 1.8, 2 * half), 0.9, 0.9)
            painter.setBrush(played)
            painter.drawRoundedRect(QRectF(marker - 0.75, 5, 1.5, self.height() - 10), 0.75, 0.75)
        else:
            painter.setBrush(QColor(_color("border")))
            painter.drawRoundedRect(QRectF(self.SIDE, center - 0.5, span, 1), 0.5, 0.5)
        if self.hasFocus():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(played, 1.5))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)

    def cancel_seek(self):
        if self.isSliderDown():
            with QSignalBlocker(self):
                self.setSliderPosition(self.value())
                self.setSliderDown(False)
            self.update()

    def event(self, event):
        if event.type() in (QEvent.UngrabMouse, QEvent.Hide, QEvent.WindowDeactivate):
            self.cancel_seek()
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.isSliderDown():
            self.cancel_seek()
            event.accept()
        else:
            super().keyPressEvent(event)

    def _seek_at(self, event):
        fraction = (event.position().x() - self.SIDE) / max(1, self.width() - 2 * self.SIDE)
        self.setSliderPosition(round(max(0, min(1, fraction)) * self.maximum()))
        self.update()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.setFocus(Qt.MouseFocusReason)
            self.setSliderDown(True)
            self._seek_at(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._seek_at(event)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isSliderDown():
            self._seek_at(event)
            self.setSliderDown(False)
        else:
            super().mouseReleaseEvent(event)


class SpeedSelector(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = _color("text" if self.isEnabled() else "disabled_text")
        painter.setPen(QPen(QColor(color), 1.4, Qt.SolidLine, Qt.RoundCap))
        x, y = self.width() - 12, self.height() / 2
        painter.drawPolyline([QPointF(x - 3, y - 1.5), QPointF(x, y + 1.5),
                              QPointF(x + 3, y - 1.5)])


class SessionName(QLabel):
    def set_name(self, name):
        self.setToolTip(name)
        self.setAccessibleName(name)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        self.setText(self.fontMetrics().elidedText(self.toolTip(), Qt.ElideRight, self.width()))

class SessionPlayback(QWidget):
    availableChanged = Signal(bool)
    POLL_MS = 45

    def __init__(self, worker, speed, capture_has_priority, parent=None):
        super().__init__(parent)
        self._worker = worker
        self._capture_has_priority = capture_has_priority
        self._row = None
        self._session_path = None
        self.session_id = None
        self._timeline = None
        self._job = None
        self._loading = False
        self._failure = ""
        self._blocked = None
        self._position = 0.0
        self._available = False
        self.capture_active = False
        self._poll = QTimer(self, interval=self.POLL_MS)
        self._poll.timeout.connect(self._update)

        self.setObjectName("SessionPlayback")
        self.setAttribute(Qt.WA_StyledBackground)
        self.title = SessionName()
        self.title.setObjectName("PlaybackSessionName")
        self.title.setTextFormat(Qt.PlainText)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.play = QPushButton()
        self.play.setObjectName("PlaybackTransport")
        self.play.clicked.connect(self._toggle)
        self.seek = WaveformSlider()
        self.seek.setAccessibleName("Playback position")
        self.seek.setTracking(False)
        self.seek.setSingleStep(5000)
        self.seek.setPageStep(15000)
        self.seek.valueChanged.connect(self._slider_seek)
        self.seek.sliderMoved.connect(self._show_position)
        self.time = QLabel()
        self.time.setObjectName("PlaybackTiming")
        self.time.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.time.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.speed = SpeedSelector()
        self.speed.setObjectName("PlaybackRate")
        fill_speeds(self.speed, speed)
        self.speed.currentIndexChanged.connect(self._speed_changed)
        self.status = QLabel()
        self.status.setObjectName("PlaybackStatus")
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status.setAccessibleName("Playback status")

        controls = QHBoxLayout()
        controls.addWidget(self.play)
        controls.setSpacing(8)
        controls.addWidget(self.time, 1)
        controls.addWidget(self.speed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        layout.addWidget(self.title)
        layout.addWidget(self.seek)
        layout.addLayout(controls)
        layout.addWidget(self.status)
        self.setStyleSheet(theme.NATIVE_QSS + f"""
            QWidget#SessionPlayback {{
                background: {_color('surface')}; border: 1px solid {_color('border')};
                border-radius: 10px;
            }}
            QLabel#PlaybackSessionName, QLabel#PlaybackTiming {{
                color: {_color('text')}; background: transparent; border: none;
                font-weight: 600;
            }}
            QLabel#PlaybackStatus {{
                color: {_color('muted')}; background: transparent; border: none;
            }}
            QPushButton#PlaybackTransport, QComboBox#PlaybackRate {{
                color: {_color('text')}; background: {_color('canvas')};
                border: 1px solid {_color('control_border')}; border-radius: 6px;
                min-height: 28px; padding: 0 8px;
            }}
            QPushButton#PlaybackTransport {{
                min-width: 66px; color: {_color('on_action')};
                background: {_color('action')}; border-color: {_color('action')};
                font-weight: 600;
            }}
            QComboBox#PlaybackRate::drop-down {{ width: 22px; border: none; }}
            QComboBox#PlaybackRate::down-arrow {{ image: none; width: 0; height: 0; }}
            QPushButton#PlaybackTransport:focus, QComboBox#PlaybackRate:focus {{
                border: 2px solid {_color('focus')}; padding: 0 7px;
            }}
            QPushButton#PlaybackTransport:hover {{
                color: {_color('text')}; background: {_color('hover')};
            }}
            QPushButton#PlaybackTransport:disabled, QComboBox#PlaybackRate:disabled {{
                color: {_color('disabled_text')}; background: {_color('surface')};
                border-color: {_color('border')};
            }}
        """)
        self._render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._size_status()

    def _size_status(self):
        margins = self.layout().contentsMargins()
        width = max(1, self.width() - margins.left() - margins.right())
        height = max(0, self.status.heightForWidth(width)) if self.status.text() else 0
        self.status.setMinimumHeight(height)

    def showEvent(self, event):
        super().showEvent(event)
        if (self._blocked is None and self.session_id is not None and self._timeline is None
                and self._job is None and not self._failure):
            self._load()

    def hideEvent(self, event):
        self.cancel()
        super().hideEvent(event)

    def cancel(self):
        self.seek.cancel_seek()
        if self._job is not None:
            self._job.cancelled.set()
            if not self._loading:
                self._position = self._job.position
            self._job = None
        self._poll.stop()
        self._loading = False
        self._render()

    def bind(self, session_id, row, recording, session_path):
        if session_id != self.session_id:
            self.cancel()
            self.session_id = session_id
            self._session_path = session_path
            self._timeline = None
            self._position = 0.0
            self._failure = ""
            self._blocked = ""
        title = row["name"] if row else "Session audio"
        if title != self.title.toolTip():
            self.title.set_name(title)
        self._row = row
        self.set_availability(row, recording)
        if (self.isVisible() and self._blocked is None and self._job is None
                and self._timeline is None and not self._failure):
            self._load()

    def set_availability(self, row, recording):
        self.capture_active = recording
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
        self._job = self._worker().submit(lambda job: load_recording(session_path(), job.cancelled))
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
            self.play_timestamp(float(url.path()), key)

    def play_timestamp(self, timestamp, key=""):
        if self._timeline and self.isVisible() and not self._blocked:
            self._start(self._timeline.seek_timestamp(timestamp, key))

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
        if self._capture_has_priority():
            self.set_availability(self._row, True)
            return
        self.cancel()
        self._position = position
        self._failure = ""
        if position < self._timeline.duration:
            self._job = self._worker().submit(
                partial(play_timeline, self._timeline, speed=self.speed.currentData()), position)
            self._poll.start()
        self._render()

    def _update(self):
        job = self._job
        if job is None:
            return
        if not self._loading:
            self._position = job.position
        if not job.result.done():
            if not self._loading:
                self._render_position()
            return
        try:
            result = job.result.result()
            if self._loading:
                self._timeline, peaks = result
                self.seek.set_peaks(peaks)
                if self._timeline is not None:
                    self._position = min(self._position, self._timeline.duration)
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
            text = f"{_time(milliseconds / 1000)} / {_time(self._timeline.duration)}"
            if text != self.time.text():
                self.time.setText(text)
        else:
            self.time.clear()

    def _render_position(self):
        if not self.seek.isSliderDown():
            milliseconds = round(self._position * 1000)
            if milliseconds != self.seek.value():
                with QSignalBlocker(self.seek):
                    self.seek.setValue(milliseconds)
                self.seek.update()
            self._show_position(self.seek.value())

    def _render(self):
        available = self._timeline is not None and self._blocked is None
        playing = self._job is not None and not self._loading
        label = "Pause" if playing else "Retry" if self._failure and not available else "Play"
        self.play.setText({"Play": "▶  Play", "Pause": "Ⅱ  Pause", "Retry": "Retry"}[label])
        self.play.setAccessibleName(label)
        self.play.setEnabled(self._blocked is None and not self._loading and (available or bool(self._failure)))
        self.seek.setEnabled(available)
        if not available:
            self.seek.set_peaks(())
        self.speed.setEnabled(available)
        with QSignalBlocker(self.seek):
            self.seek.setMaximum(round(self._timeline.duration * 1000) if available else 0)
        self._render_position()
        if not available:
            self.time.clear()
        self.seek.update()
        message = self._blocked or self._failure or ("Checking saved audio…" if self._loading else "")
        if message != self.status.text():
            self.status.setText(message)
            self._size_status()
        self.status.setVisible(bool(message))
        if available != self._available:
            self._available = available
            self.availableChanged.emit(available)
