"""Local audio playback across stored formats, transport and navigation."""

import json
import os
from datetime import datetime, timedelta
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTextBrowser

from src.app.workspace import playback as ui
from src.audio import playback
from src.audio.compactor import compact_session
from src.audio.session_audio import SAMPLE_RATE, Segment
from test_bu224 import app, host


START = datetime(2026, 12, 13, 10, 0, 0, 125000)


def chunk(session, source, offset, samples, duration=1):
    start = START + timedelta(seconds=offset)
    end = start + timedelta(seconds=duration)
    path = session / "audio" / source / f"{start:%Y%m%d_%H%M%S}_{end:%Y%m%d_%H%M%S}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, samples, SAMPLE_RATE)
    path.with_suffix(".json").write_text(json.dumps({
        "file_path": str(path), "timestamp_start": start.isoformat(), "timestamp_end": end.isoformat(),
    }))
    return path


def tone(hz, amplitude=0.25):
    return amplitude * np.sin(np.arange(SAMPLE_RATE) * hz * 2 * np.pi / SAMPLE_RATE)


@pytest.mark.parametrize("compressed", [False, True])
def test_tracks_gaps_overlap_and_chunk_timestamp(tmp_path, compressed):
    mic = tone(440)
    system = tone(680)
    chunk(tmp_path, "mic", 0, mic)
    chunk(tmp_path, "system", 0.5, system)
    last = chunk(tmp_path, "mic", 4, np.concatenate([np.ones(3200) * 0.9, mic]))
    if compressed:
        assert compact_session(tmp_path).compacted
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    cancelled = Event()
    timeline = playback.load_timeline(tmp_path, cancelled)
    assert timeline.duration == 5
    assert timeline.seek_timestamp(START.timestamp() + 2.5) == 2.5
    assert timeline.seek_timestamp(int(START.timestamp() + 4), f"mic/{last.name}") == 4
    first = timeline.read(0, SAMPLE_RATE // 2, cancelled)
    both = timeline.read(SAMPLE_RATE // 2, SAMPLE_RATE, cancelled)
    system_only = timeline.read(SAMPLE_RATE, SAMPLE_RATE * 3 // 2, cancelled)
    gap = timeline.read(SAMPLE_RATE * 2, SAMPLE_RATE * 4, cancelled)
    last = timeline.read(SAMPLE_RATE * 4, SAMPLE_RATE * 5, cancelled)
    tolerance = 0.035 if compressed else 0.0001
    for actual, expected in zip(
        (first, both, system_only, last),
        (mic[:8000], (mic[8000:] + system[:8000]) / 2, system[8000:], mic),
    ):
        assert np.sqrt(np.mean((actual - expected) ** 2)) < tolerance
    assert not gap.any()
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_mixed_opus_and_new_wav(tmp_path):
    chunk(tmp_path, "mic", 0, tone(440))
    assert compact_session(tmp_path).compacted
    chunk(tmp_path, "mic", 4, tone(680))
    timeline = playback.load_timeline(tmp_path, Event())
    assert timeline.duration == 5
    assert len(timeline.tracks[0].clips) == 2


def test_missing_and_corrupt_files_do_not_get_a_duration(tmp_path):
    with pytest.raises(playback.PlaybackError, match="No saved audio"):
        playback.load_timeline(tmp_path, Event())
    damaged = chunk(tmp_path, "system", 0, tone(440))
    damaged.write_bytes(b"Invalid WAV")
    with pytest.raises(playback.PlaybackError, match="could not be read"):
        playback.load_timeline(tmp_path, Event())
    damaged.unlink()
    (tmp_path / "audio" / "mic.opus").write_bytes(b"Invalid Opus")
    with pytest.raises(playback.PlaybackError, match="could not be read"):
        playback.load_timeline(tmp_path, Event())


class Output:
    samplerate = 48000
    channels = 2
    latency = 0

    def __init__(self, on_write=lambda: None):
        self.pcm = []
        self.active = False
        self.closed = False
        self.drained = False
        self.aborted = False
        self.on_write = on_write

    def start(self):
        self.active = True

    def write(self, pcm):
        self.pcm.append(pcm)
        self.on_write()

    def stop(self):
        self.active = False
        self.drained = True

    def abort(self):
        self.active = False
        self.aborted = True

    def close(self):
        self.closed = True


@pytest.mark.parametrize("speed", [0.5, 1.0, 2.0])
def test_transport_seeks_resamples_and_drains(tmp_path, speed):
    chunk(tmp_path, "mic", 0, tone(440))
    timeline = playback.load_timeline(tmp_path, Event())
    output = Output()
    job = playback.PlaybackJob(0.25)
    playback.play_timeline(timeline, job, speed, lambda: output)
    assert job.position == 1
    assert output.drained and output.closed
    pcm = np.concatenate(output.pcm)
    assert pcm.shape == (round(0.75 * output.samplerate / speed), 2)
    assert pcm[0, 0] == pytest.approx(tone(440)[4000], abs=0.001)
    np.testing.assert_array_equal(pcm[:, 0], pcm[:, 1])


def test_pause_releases_output_and_resume_uses_paused_position(tmp_path):
    chunk(tmp_path, "mic", 0, tone(440))
    timeline = playback.load_timeline(tmp_path, Event())
    job = playback.PlaybackJob(0.5)
    output = Output(job.cancelled.set)
    playback.play_timeline(timeline, job, 1, lambda: output)
    assert output.aborted and output.closed
    assert job.position == pytest.approx(0.52)
    resumed = Output()
    playback.play_timeline(timeline, playback.PlaybackJob(job.position), 1, lambda: resumed)
    assert sum(map(len, resumed.pcm)) == 23040


def test_device_error_is_actionable(tmp_path):
    chunk(tmp_path, "mic", 0, tone(440))
    timeline = playback.load_timeline(tmp_path, Event())

    def no_device():
        raise RuntimeError("no sound device")

    with pytest.raises(playback.PlaybackError, match="Check your sound settings"):
        playback.play_timeline(timeline, playback.PlaybackJob(0), 1, no_device)


def wait_for(predicate, timeout=2):
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.005)
    assert predicate()


def setup_overview(host, app, monkeypatch, tmp_path, *, origin="recording", path=None):
    manager = host.session_manager
    sid = manager.db.create_session("Playback fixture", START, status="completed", origin=origin)
    sound_path = path or tmp_path / str(sid)
    monkeypatch.setattr(manager, "_get_session_path", lambda which: tmp_path / str(which), raising=False)
    monkeypatch.setattr(host, "_run_document_job", lambda run, done: done(run(), None))
    host.show()
    host._open_session_overview(sid)
    app.processEvents()
    return host.session_overview, sound_path


def test_focused_transcript_explicit_play_seek_and_recording_guard(host, app, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    later = chunk(path, "system", 4, tone(680))
    overview.db.add_transcript(
        overview.sid, START + timedelta(seconds=4), "<literal> transcript", "system",
        audio_file=f"system/{later.name}",
    )
    plays = []

    def play(timeline, job, speed):
        plays.append((job.position, speed))

    monkeypatch.setattr(ui, "play_timeline", play)
    host._set_preference(playback.SPEED_PREFERENCE, 1.25)
    overview.open_source("Transcript")
    player = overview.playback
    wait_for(player.play.isEnabled)
    browser = overview.detail.findChild(QTextBrowser)
    assert "<literal> transcript" in browser.toPlainText()
    assert not plays
    player.seek.setValue(2000)
    assert not plays
    html = browser.toHtml()
    link = html.split('href="')[1].split('"')[0]
    browser.anchorClicked.emit(QUrl(link))
    wait_for(lambda: bool(plays))
    assert plays == [(4, 1.25)]

    manager = host.session_manager
    manager.start_session("Active capture")
    overview.refresh_recording()
    active = manager.current
    assert "Stop the current recording" in player.status.text()
    assert not player.play.isEnabled()
    browser.anchorClicked.emit(QUrl(link))
    assert manager.current is active and not manager.stops
    assert len(plays) == 1
    manager.stop_session()
    overview.refresh_recording()
    wait_for(player.play.isEnabled)
    assert len(plays) == 1


@pytest.mark.parametrize(("origin", "removed", "message"), [
    ("text", None, "imported transcript"),
    ("recording", 123, "audio was removed"),
    ("recording", None, "No saved audio"),
])
def test_unavailable_audio_keeps_transcript_open(host, app, monkeypatch, tmp_path, origin, removed, message):
    overview, _ = setup_overview(host, app, monkeypatch, tmp_path, origin=origin)
    overview.db.update_session(overview.sid, audio_removed_at=removed)
    overview.db.add_transcript(overview.sid, START, "Readable transcript", "mic")
    overview.refresh_recording()
    overview.open_source("Transcript")
    wait_for(lambda: message in overview.playback.status.text())
    assert not overview.playback.time.text()
    assert not overview.playback.seek.isEnabled()
    assert "Readable transcript" in overview.detail.findChild(QTextBrowser).toPlainText()


def test_long_decode_does_not_block_qt_and_session_switch_cancels(host, app, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    chunk(path, "mic", 10800, tone(440))
    entered = Event()
    release = Event()
    output = Output()
    original = Segment.read

    def slow_read(segment, *args, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(segment, *args, **kwargs)

    monkeypatch.setattr(ui, "play_timeline", lambda timeline, job, speed: playback.play_timeline(
        timeline, job, speed, lambda: output))
    overview.open_source("Transcript")
    player = overview.playback
    wait_for(player.play.isEnabled)
    assert player.time.text() == "0:00 / 3:00:01"
    monkeypatch.setattr(Segment, "read", slow_read)
    player.seek.setValue(10800000)
    player.play.click()
    wait_for(entered.is_set)
    job = player._job
    try:
        ticked = []
        QTimer.singleShot(0, lambda: ticked.append(True))
        wait_for(lambda: bool(ticked))
        replacement = overview.db.create_session("Next", START, status="completed")
        host._open_session_overview(replacement)
        assert job.cancelled.is_set()
    finally:
        release.set()
    wait_for(job.result.done)
    assert output.closed and not output.pcm


def test_waveform_samples_real_audio_and_keeps_gaps(tmp_path):
    chunk(tmp_path, "mic", 0, tone(440, 0.08))
    chunk(tmp_path, "system", 4, tone(680, 0.60))
    cancelled = Event()
    timeline, peaks = playback.load_recording(tmp_path, cancelled)
    assert timeline.duration == 5
    assert len(peaks) == 180
    assert max(peaks[:36]) == pytest.approx(0.08, abs=0.001)
    assert max(peaks[36:144]) == 0
    assert max(peaks[144:]) == pytest.approx(0.60, abs=0.001)
    cancelled.set()
    assert playback.waveform_envelope(timeline, cancelled) == ()


def test_docked_player_survives_layouts_and_cancels_on_switch(host, app, monkeypatch, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QToolButton

    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    later = chunk(path, "system", 4, tone(680))
    host.session_manager.db.add_transcript(
        overview.sid, START + timedelta(seconds=4), "Seek in the dock", "system",
        audio_file=f"system/{later.name}",
    )
    starts, release = [], Event()

    def play(_timeline, job, speed):
        starts.append(job.position)
        assert release.wait(5)

    monkeypatch.setattr(ui, "play_timeline", play)
    host._show_workspace("chat")
    host._select_session_by_id(overview.sid)
    dock = host.dock_workspace
    player = host._dock_playback
    assert dock.apply(["Chat", "Transcript"])
    wait_for(player.play.isEnabled)
    assert player.title.toolTip() == "Playback fixture"
    assert player.seek.peaks and max(player.seek.peaks) > 0
    assert not starts
    assert dock.apply(["Transcript"])
    wait_for(player.isVisible)
    assert host._dock_playback is player
    QTest.mouseClick(player.seek, Qt.LeftButton,
                     pos=QPoint(player.seek.width() // 2, player.seek.height() // 2))
    assert player.seek.value() == pytest.approx(2500, abs=30)
    QTest.keyClick(player.seek, Qt.Key_Left)
    assert player.seek.value() == 0
    QTest.keyClick(player.seek, Qt.Key_Right)
    assert player.seek.value() == 5000
    assert not starts

    marker = next(button for button in host.right_shell.findChildren(QToolButton)
                  if button.accessibleName().startswith("Play from"))
    manager = host.session_manager
    manager.start_session("Live capture")
    marker.click()  # Guard immediately, before the next UI refresh.
    assert not starts and not marker.isEnabled()
    assert "Stop the current recording" in player.status.text()
    assert manager.current is not None and not manager.stops
    manager.stop_session()
    host._refresh_recording_indicator()
    wait_for(marker.isEnabled)
    marker.click()
    wait_for(lambda: starts == [4])
    job = player._job
    try:
        other = host.session_manager.db.create_session("Other audio", START, status="completed")
        host._select_session_by_id(other)
        assert job.cancelled.is_set()
        assert player.session_id == other
        assert player.title.toolTip() == "Other audio"
        assert not player.seek.peaks
    finally:
        release.set()
    wait_for(lambda: "No saved audio" in player.status.text())
    assert starts == [4]


def test_docked_waveform_load_cancels_when_hidden(host, app, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    entered, release = Event(), Event()
    actual = playback.waveform_envelope

    def delayed(timeline, cancelled):
        entered.set()
        assert release.wait(5)
        return actual(timeline, cancelled)

    monkeypatch.setattr(playback, "waveform_envelope", delayed)
    host._show_workspace("chat")
    assert host.dock_workspace.apply(["Transcript"])
    player = host._dock_playback
    wait_for(entered.is_set)
    job = player._job
    try:
        assert "Checking saved audio" in player.status.text()
        host._show_workspace("overview")
        assert job.cancelled.is_set()
        assert not player.isVisible()
    finally:
        release.set()
    wait_for(job.result.done)
    overview.open_source("Transcript")
    wait_for(overview.playback.play.isEnabled)
    assert overview.playback.seek.peaks
    assert type(player) is type(overview.playback)
