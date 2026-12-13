"""Bounded local playback on the recorded timeline, independent of capture."""

import logging
import math
from bisect import bisect_right
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread

import numpy as np
import soundfile as sf

from .session_audio import SAMPLE_RATE, Segment, list_segments

logger = logging.getLogger(__name__)
SPEED_PREFERENCE = "session_playback_speed"
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)
SPEED_HELP = "Choose how quickly recorded session audio plays."


def playback_speed(value):
    return float(value) if value in SPEEDS else 1.0


class PlaybackError(Exception):
    """An explanation and recovery action that can be shown in the transcript."""


MISSING_AUDIO = "No saved audio was found. Check the session data folder or import a copy of the recording."
UNREADABLE_AUDIO = "This recording could not be read. Restore its audio files or import a playable copy."
OUTPUT_ERROR = "Could not play through the system output. Check your sound settings and try Play again."


@dataclass(frozen=True)
class Clip:
    segment: Segment
    first: int
    last: int
    skip: float


@dataclass(frozen=True)
class Track:
    clips: tuple[Clip, ...]
    ends: tuple[int, ...]

    def add_to(self, samples, counts, start, stop, cancelled):
        i = bisect_right(self.ends, start)
        while i < len(self.clips) and not cancelled.is_set():
            clip = self.clips[i]
            if clip.first >= stop:
                break
            first, last = max(start, clip.first), min(stop, clip.last)
            if first < last:
                region = slice(first - start, last - start)
                decoded = clip.segment.read(
                    (first - clip.first) / SAMPLE_RATE,
                    (last - clip.first) / SAMPLE_RATE,
                    skip=clip.skip,
                )
                if cancelled.is_set():
                    return
                # Resampling and Opus index times can differ by a few samples.
                if len(decoded) < last - first - SAMPLE_RATE // 200 or not len(decoded):
                    raise PlaybackError(UNREADABLE_AUDIO)
                used = slice(region.start, region.start + min(last - first, len(decoded)))
                samples[used] += decoded[:last - first]
                counts[used] += 1
            i += 1


@dataclass(frozen=True)
class Timeline:
    origin: float
    frames: int
    tracks: tuple[Track, ...]
    chunk_starts: dict[str, int]

    @property
    def duration(self):
        return self.frames / SAMPLE_RATE

    def seek_timestamp(self, timestamp, chunk_key=""):
        # Original rows store whole seconds but retain the chunk identity.
        if chunk_key in self.chunk_starts:
            return self.chunk_starts[chunk_key] / SAMPLE_RATE
        return max(0, min(self.duration, timestamp - self.origin))

    def read(self, first, stop, cancelled):
        samples = np.zeros(stop - first, dtype=np.float32)
        counts = np.zeros(stop - first, dtype=np.int32)
        try:
            for track in self.tracks:
                track.add_to(samples, counts, first, stop, cancelled)
        except (OSError, RuntimeError, ValueError) as exc:
            raise PlaybackError(UNREADABLE_AUDIO) from exc
        return samples / np.maximum(counts, 1, out=counts).astype(np.float32)


def load_timeline(session_path, cancelled):
    """Read only metadata and audio headers. All offsets use the same clock."""
    if cancelled.is_set():
        return None
    try:
        sources = [list_segments(session_path, source) for source in ("mic", "system")]
        files = Path(session_path) / "audio"
        for name, segments in zip(("mic", "system"), sources):
            if (files / f"{name}.opus").exists() and not any(s.compacted for s in segments):
                raise PlaybackError(UNREADABLE_AUDIO)
        starts = [segment.start.timestamp() for segments in sources for segment in segments]
        if not starts:
            raise PlaybackError(MISSING_AUDIO)
        origin = min(starts)
        headers = {}
        tracks = []
        chunk_starts = {}
        total = 0
        for segments in sources:
            clips, ends = [], []
            for segment in segments:
                if cancelled.is_set():
                    return None
                if segment.path not in headers:
                    headers[segment.path] = sf.info(segment.path)
                info = headers[segment.path]
                skip, length = segment.playback_bounds(info.frames, info.samplerate)
                if (not length or (segment.offset or 0) + length >
                        info.frames / info.samplerate + 0.005):
                    raise PlaybackError(UNREADABLE_AUDIO)
                first = round((segment.start.timestamp() - origin) * SAMPLE_RATE)
                last = first + round(length * SAMPLE_RATE)
                clips.append(Clip(segment, first, last, skip))
                chunk_starts[segment.key] = first
                # A prefix maximum allows seeking even when chunks overlap.
                ends.append(max(last, ends[-1] if ends else 0))
            if ends:
                tracks.append(Track(tuple(clips), tuple(ends)))
                total = max(total, ends[-1])
        return Timeline(origin, total, tuple(tracks), chunk_starts)
    except (OSError, RuntimeError, ValueError, OverflowError) as exc:
        raise PlaybackError(UNREADABLE_AUDIO) from exc



def waveform_envelope(timeline, cancelled, bars=180):
    """Read representative audio peaks in fixed timeline bins.

    Bound sampling per bin for long sessions. Intersect each bin with the
    recordings first so timestamp gaps stay silent even in a sparse session.
    """
    bars = min(bars, timeline.frames)
    if not bars:
        return ()
    peaks = []
    dense = timeline.frames // bars <= SAMPLE_RATE // 20
    buffer = np.empty(0, dtype=np.float32)
    buffer_start = 0
    for index in range(bars):
        if cancelled.is_set():
            return ()
        first = index * timeline.frames // bars
        last = (index + 1) * timeline.frames // bars
        if dense:
            if last > buffer_start + len(buffer):
                buffer_start = first
                buffer = timeline.read(first, min(timeline.frames, first + SAMPLE_RATE // 2), cancelled)
            samples = buffer[first - buffer_start:last - buffer_start]
        else:
            # Sample the largest recorded interval in a wide bin.
            region = (0, 0)
            for track in timeline.tracks:
                start = bisect_right(track.ends, first)
                for clip_index in range(start, len(track.clips)):
                    if cancelled.is_set():
                        return ()
                    clip = track.clips[clip_index]
                    if clip.first >= last:
                        break
                    begin, end = max(first, clip.first), min(last, clip.last)
                    if end - begin > region[1] - region[0]:
                        region = (begin, end)
            begin, end = region
            samples = ()
            if end > begin:
                length = min(end - begin, SAMPLE_RATE // 20)
                middle = (begin + end - length) // 2
                samples = timeline.read(middle, middle + length, cancelled)
        peaks.append(min(1.0, float(np.max(np.abs(samples)))) if len(samples) else 0.0)
    return tuple(peaks)

def load_recording(session_path, cancelled):
    timeline = load_timeline(session_path, cancelled)
    if timeline is None:
        return None, ()
    return timeline, waveform_envelope(timeline, cancelled)

def system_output():
    import sounddevice as sd

    device = sd.query_devices(kind="output")
    channels = min(2, device["max_output_channels"])
    return sd.OutputStream(
        samplerate=device["default_samplerate"], channels=channels,
        dtype="float32", latency="low",
    )


def play_timeline(timeline, job, speed, open_output=system_output):
    """Decode half-second windows and submit short blocks to the default device."""
    if job.cancelled.is_set():
        return
    stream = None
    try:
        stream = open_output()
        if job.cancelled.is_set():
            return
        rate = stream.samplerate
        channels = stream.channels
        step = SAMPLE_RATE * speed / rate
        start = round(job.position * SAMPLE_RATE)
        output_frames = math.ceil((timeline.frames - start) / step)
        batch = max(1, int(rate / 2))
        block = max(1, int(rate / 50))
        started = False
        for offset in range(0, output_frames, batch):
            if job.cancelled.is_set():
                return
            end = min(offset + batch, output_frames)
            positions = start + np.arange(offset, end) * step
            first = int(positions[0])
            last = min(timeline.frames, int(positions[-1]) + 2)
            samples = timeline.read(first, last, job.cancelled)
            if job.cancelled.is_set():
                return
            output = np.interp(positions - first, np.arange(len(samples)), samples).astype(np.float32)
            if not started:
                stream.start()
                started = True
            for index in range(0, len(output), block):
                if job.cancelled.is_set():
                    return
                pcm = np.repeat(output[index:index + block, None], channels, axis=1)
                stream.write(pcm)
                submitted = start + (offset + index + len(pcm)) * step
                # The device may still be playing previously submitted frames.
                heard = submitted - stream.latency * SAMPLE_RATE * speed
                job.position = min(timeline.duration, max(start, heard) / SAMPLE_RATE)
        if started and not job.cancelled.is_set():
            stream.stop()
            job.position = timeline.duration
    except PlaybackError:
        raise
    except Exception as exc:
        raise PlaybackError(OUTPUT_ERROR) from exc
    finally:
        if stream is not None:
            try:
                try:
                    if stream.active:
                        stream.abort()
                finally:
                    stream.close()
            except Exception:
                logger.debug("Could not release the playback stream cleanly", exc_info=True)


class PlaybackJob:
    def __init__(self, position):
        self.cancelled = Event()
        self.result = Future()
        self.position = position


class PlaybackWorker:
    """Serialize output ownership and keep all file and device work off Qt."""

    def __init__(self):
        self._queue = SimpleQueue()
        self._current = None
        self._closed = False
        self._thread = Thread(target=self._run, name="session-playback", daemon=True)
        self._thread.start()

    def submit(self, work, position=0):
        self.cancel()
        job = PlaybackJob(position)
        self._current = job
        self._queue.put((work, job))
        return job

    def cancel(self):
        if self._current is not None:
            self._current.cancelled.set()

    def close(self):
        if not self._closed:
            self._closed = True
            self.cancel()
            self._queue.put(None)

    def _run(self):
        while (item := self._queue.get()) is not None:
            work, job = item
            if job.cancelled.is_set():
                job.result.cancel()
                continue
            try:
                job.result.set_result(work(job))
            except Exception as exc:
                logger.debug("Session playback job failed", exc_info=True)
                job.result.set_exception(exc)
