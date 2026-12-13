"""Read stored session audio through its original chunk identities."""

import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import soundfile as sf

from .compactor import IMPORTED_SUFFIX, SAMPLE_RATE, _chunk_times, _load_metadata

logger = logging.getLogger(__name__)
AUDIO_REMOVED = "Audio was removed to save space"


@dataclass(frozen=True)
class Segment:
    key: str
    path: Path
    start: datetime
    end: datetime | None
    duration: float | None
    offset: float | None = None

    @property
    def compacted(self) -> bool:
        return self.offset is not None

    def playback_bounds(self, frames: int, rate: int) -> tuple[float, float]:
        """Return the leading overlap to skip and the playable length in seconds."""
        if self.compacted:
            return 0, self.duration
        if self.end is not None and IMPORTED_SUFFIX not in self.path.stem:
            # Match the compactor: live chunks can include the preceding chunk's tail.
            wanted = round((self.end - self.start).total_seconds() * rate)
            if 0 < wanted < frames:
                return (frames - wanted) / rate, wanted / rate
        return 0, frames / rate

    def read(self, start: float = 0, end: float | None = None, *,
             skip: float = 0) -> np.ndarray:
        """Read a piece of this segment as 16 kHz mono float32."""
        with sf.SoundFile(self.path) as audio:
            rate = audio.samplerate
            origin = round(((self.offset or 0) + skip) * rate)
            begin = origin + round(start * rate)
            stop = end if end is not None else self.duration
            limit = audio.frames if stop is None else origin + round(stop * rate)
            audio.seek(min(begin, audio.frames))
            samples = audio.read(max(0, limit - begin), dtype="float32", always_2d=True).mean(axis=1)
        if rate == SAMPLE_RATE or not len(samples):
            return samples

        import av

        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
        frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="flt", layout="mono")
        frame.sample_rate = rate
        frames = resampler.resample(frame) + resampler.resample(None)
        return (np.concatenate([frame.to_ndarray().reshape(-1) for frame in frames])
                if frames else np.empty(0, dtype=np.float32))


def _indexed_segments(audio: Path, source: str) -> list[Segment]:
    opus = audio / f"{source}.opus"
    if not opus.is_file():
        return []
    try:
        index = json.loads((audio / f"{source}.index.json").read_text())
        segments = []
        for chunk in index["chunks"]:
            name = chunk["file"]
            offset, duration = float(chunk["offset"]), float(chunk["duration"])
            if (Path(name).name != name or "/" in name or "\\" in name or not name.endswith(".wav")
                    or not all(math.isfinite(value) and value >= 0 for value in (offset, duration))):
                raise ValueError("Invalid audio segment")
            start = (datetime.fromisoformat(chunk["start"]) if chunk["start"]
                     else datetime.fromtimestamp(opus.stat().st_mtime) + timedelta(seconds=offset))
            end = (datetime.fromisoformat(chunk["end"]) if chunk["end"]
                   else start + timedelta(seconds=duration))
            segments.append(Segment(f"{source}/{name}", opus, start, end, duration, offset))
        return segments
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        logger.warning("Cannot read the audio index for %s: %s", opus, exc)
        return []


def list_segments(session_path, source: str) -> list[Segment]:
    """List chunks without decoding. Include any new WAVs from a resumed session."""
    source = "mic" if source == "microphone" else source
    audio = Path(session_path) / "audio"
    directory = audio / source
    indexed = _indexed_segments(audio, source)
    covered = {segment.key for segment in indexed}
    metadata = _load_metadata(directory)
    for wav in directory.glob("*.wav"):
        key = f"{source}/{wav.name}"
        if key in covered or not wav.is_file():
            continue
        try:
            times = _chunk_times(wav, metadata)
            if times:
                start, end = times
            else:
                try:
                    start = datetime.strptime(wav.stem[:15], "%Y%m%d_%H%M%S")
                except ValueError:
                    start = datetime.fromtimestamp(wav.stat().st_mtime)
                end = None
            indexed.append(Segment(key, wav, start, end, None))
        except (OSError, ValueError) as exc:
            logger.warning("Cannot read the audio timestamps for %s: %s", wav, exc)
    return sorted(indexed, key=lambda segment: (segment.start.timestamp(), segment.key))


def iter_segments(session_path, source: str):
    """Yield (start datetime, end datetime, samples) in original chunk order."""
    for segment in list_segments(session_path, source):
        samples = segment.read()
        end = segment.end or segment.start + timedelta(seconds=len(samples) / SAMPLE_RATE)
        yield segment.start, end, samples


def has_audio(session_path) -> bool:
    """Check for stored WAVs or indexed Opus without decoding audio."""
    audio = Path(session_path) / "audio"
    return (any(path.is_file() for path in audio.glob("*/*.wav"))
            or any(segment.duration for path in audio.glob("*.opus")
                   for segment in _indexed_segments(audio, path.stem)))
