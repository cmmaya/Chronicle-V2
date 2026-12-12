"""Compress a finished session's audio (BU172).

A session's audio is written as ~5 s WAV chunks per source
(``audio/<source>/<start>_<end>*.wav``, consecutive live chunks sharing about
a second of overlap). :func:`compact_session` merges each source's chunks, in
time order and without the overlap, into one Opus file ``audio/<source>.opus``
plus ``audio/<source>.index.json`` that maps every original chunk's
timestamps to offsets in that file. The WAVs (and their JSON metadata) are
deleted only after the Opus file has been written, read back and found to be
as long as expected, so a crash or a failed check never costs audio.
"""
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np
import soundfile as sf

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME_SAMPLES = 320  # 20 ms at 16 kHz: a frame size Opus accepts
DEFAULT_QUALITY = 'balanced'
QUALITY_BITRATES = {'small': 16000, 'balanced': 24000, 'high': 32000}
VERIFY_TOLERANCE_SECONDS = 1.0
IMPORTED_SUFFIX = '_import'  # imported chunks don't overlap (audio/importer.py)

_NAME_TIMES = re.compile(r'^(\d{8}_\d{6})_(\d{8}_\d{6})')


@dataclass
class SourceResult:
    source: str
    chunks: int = 0
    duration: float = 0.0
    bytes_before: int = 0
    bytes_after: int = 0
    skipped: Optional[str] = None  # why nothing was compacted


@dataclass
class CompactResult:
    sources: List[SourceResult] = field(default_factory=list)

    @property
    def compacted(self) -> bool:
        return any(s.chunks and not s.skipped for s in self.sources)

    @property
    def bytes_saved(self) -> int:
        return sum(max(0, s.bytes_before - s.bytes_after) for s in self.sources if not s.skipped)

    @property
    def errors(self) -> List[str]:
        return [f'{s.source}: {s.skipped}' for s in self.sources
                if s.skipped and s.skipped.startswith('failed')]


def bitrate_for(quality: str) -> int:
    return QUALITY_BITRATES.get(quality, QUALITY_BITRATES[DEFAULT_QUALITY])


def has_wav_chunks(session_path) -> bool:
    return any((Path(session_path) / 'audio').glob('*/*.wav'))


def has_compacted_audio(session_path) -> bool:
    return any((Path(session_path) / 'audio').glob('*.opus'))


def compact_session(session_path, bitrate: int = QUALITY_BITRATES[DEFAULT_QUALITY],
                    progress: Optional[Callable[[str], None]] = None) -> CompactResult:
    """Compact every source of the session at ``session_path``. Never raises
    for a bad source: its WAVs stay and the reason is in the result."""
    audio = Path(session_path) / 'audio'
    result = CompactResult()
    if not audio.is_dir():
        return result
    for source_dir in sorted(p for p in audio.iterdir() if p.is_dir()):
        if not any(source_dir.glob('*.wav')):
            continue
        if progress:
            progress(source_dir.name)
        try:
            result.sources.append(_compact_source(audio, source_dir, bitrate))
        except Exception as exc:  # noqa: BLE001 - one source must not stop the other
            logger.exception(f'Compacting {source_dir} failed; WAVs kept')
            result.sources.append(SourceResult(source_dir.name, skipped=f'failed ({exc})'))
    return result


def _chunk_times(wav: Path, meta: Dict[str, dict]):
    """``(start, end)`` datetimes of a chunk: from its JSON metadata (exact),
    else from its file name (whole seconds)."""
    info = meta.get(wav.name)
    if info:
        try:
            return (datetime.fromisoformat(info['timestamp_start']),
                    datetime.fromisoformat(info['timestamp_end']))
        except (KeyError, ValueError):
            pass
    found = _NAME_TIMES.match(wav.name)
    if not found:
        return None
    return tuple(datetime.strptime(g, '%Y%m%d_%H%M%S') for g in found.groups())


def _load_metadata(source_dir: Path) -> Dict[str, dict]:
    meta = {}
    for path in source_dir.glob('*.json'):
        try:
            data = json.loads(path.read_text())
            meta[Path(data['file_path']).name] = data
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return meta


def _read_mono(wav: Path) -> np.ndarray:
    data, rate = sf.read(str(wav), dtype='int16', always_2d=True)
    mono = data.mean(axis=1).astype(np.int16) if data.shape[1] > 1 else data[:, 0]
    if rate != SAMPLE_RATE and len(mono):
        target = int(round(len(mono) * SAMPLE_RATE / rate))
        positions = np.linspace(0, len(mono) - 1, target)
        mono = np.interp(positions, np.arange(len(mono)), mono).astype(np.int16)
    return mono


def _new_audio(wav: Path, samples: np.ndarray, times) -> np.ndarray:
    """The part of a live chunk not already in the previous one: a live chunk
    starts with ``overlap`` seconds the previous chunk ends with, while its
    timestamps cover only the new audio."""
    if times is None or IMPORTED_SUFFIX in wav.stem:
        return samples
    wanted = int(round((times[1] - times[0]).total_seconds() * SAMPLE_RATE))
    if 0 < wanted < len(samples):
        return samples[len(samples) - wanted:]
    return samples


def _opus_duration(path: Path) -> float:
    import av
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        if stream.duration is not None and stream.time_base is not None:
            return float(stream.duration * stream.time_base)
        return (container.duration or 0) / 1_000_000


def _encode_opus(path: Path, segments: List[np.ndarray], bitrate: int) -> None:
    import av
    out = av.open(str(path), 'w', format='ogg')
    try:
        stream = out.add_stream('libopus', rate=SAMPLE_RATE)
        stream.bit_rate = bitrate
        stream.layout = 'mono'
        fifo = av.AudioFifo()
        pts = 0

        def drain(final: bool) -> None:
            nonlocal pts
            while True:
                frame = fifo.read(FRAME_SAMPLES, partial=final)
                if frame is None:
                    return
                frame.pts = pts
                pts += frame.samples
                for packet in stream.encode(frame):
                    out.mux(packet)

        for samples in segments:
            for begin in range(0, len(samples), SAMPLE_RATE * 30):
                block = samples[begin:begin + SAMPLE_RATE * 30]
                frame = av.AudioFrame.from_ndarray(block.reshape(1, -1), format='s16', layout='mono')
                frame.sample_rate = SAMPLE_RATE
                fifo.write(frame)
                drain(False)
        drain(True)
        for packet in stream.encode(None):
            out.mux(packet)
    finally:
        out.close()


def _compact_source(audio: Path, source_dir: Path, bitrate: int) -> SourceResult:
    source = source_dir.name
    res = SourceResult(source)
    opus_path = audio / f'{source}.opus'
    index_path = audio / f'{source}.index.json'
    wavs = sorted(source_dir.glob('*.wav'))
    res.chunks = len(wavs)
    res.bytes_before = sum(w.stat().st_size for w in wavs)

    if opus_path.exists() or index_path.exists():
        return _finish_interrupted(source_dir, wavs, opus_path, index_path, res)

    meta = _load_metadata(source_dir)
    entries = []
    segments = []
    offset = 0.0
    timed = [(w, _chunk_times(w, meta)) for w in wavs]
    # Chronological order; the file name breaks ties (and orders unnamed files).
    timed.sort(key=lambda item: (item[1][0] if item[1] else datetime.min, item[0].name))
    for wav, times in timed:
        samples = _new_audio(wav, _read_mono(wav), times)
        length = len(samples) / SAMPLE_RATE
        entries.append({
            'file': wav.name,
            'start': times[0].isoformat() if times else None,
            'end': times[1].isoformat() if times else None,
            'offset': round(offset, 3),
            'duration': round(length, 3),
        })
        segments.append(samples)
        offset += length
    if offset <= 0:
        res.skipped = 'no audio in chunks'
        return res

    tmp_opus = opus_path.with_name(opus_path.name + '.part')
    tmp_index = index_path.with_name(index_path.name + '.part')
    try:
        _encode_opus(tmp_opus, segments, bitrate)
        actual = _opus_duration(tmp_opus)
        if abs(actual - offset) > VERIFY_TOLERANCE_SECONDS:
            raise ValueError(f'compressed file is {actual:.1f}s, expected {offset:.1f}s')
        tmp_index.write_text(json.dumps({
            'version': 1, 'source': source, 'codec': 'opus', 'bitrate': bitrate,
            'sample_rate': SAMPLE_RATE, 'duration': round(offset, 3), 'chunks': entries,
        }, indent=1))
        tmp_index.replace(index_path)
        tmp_opus.replace(opus_path)
    except Exception as exc:  # noqa: BLE001 - WAVs stay on any failure
        for leftover in (tmp_opus, tmp_index):
            leftover.unlink(missing_ok=True)
        index_path.unlink(missing_ok=True)
        res.skipped = f'failed ({exc})'
        logger.error(f'Compacting {source_dir} failed, WAVs kept: {exc}')
        return res

    res.duration = offset
    res.bytes_after = opus_path.stat().st_size
    _delete_chunks(source_dir, wavs)
    logger.info(f'Compacted {len(wavs)} {source} chunks: {res.bytes_before} -> {res.bytes_after} bytes')
    return res


def _finish_interrupted(source_dir, wavs, opus_path, index_path, res) -> SourceResult:
    """A compacted file already exists next to WAVs: either a previous run
    stopped before deleting them, or the session was resumed and recorded
    more. Delete only WAVs the verified index lists; keep anything else."""
    try:
        index = json.loads(index_path.read_text())
        listed = {c['file'] for c in index['chunks']}
        if abs(_opus_duration(opus_path) - index['duration']) > VERIFY_TOLERANCE_SECONDS:
            raise ValueError('compressed file does not match its index')
    except Exception as exc:  # noqa: BLE001
        res.skipped = f'failed ({exc})'
        return res
    covered = [w for w in wavs if w.name in listed]
    _delete_chunks(source_dir, covered)
    res.bytes_after = opus_path.stat().st_size
    res.skipped = 'already compacted' if len(covered) == len(wavs) else 'newer chunks kept as WAV'
    return res


def _delete_chunks(source_dir: Path, wavs: List[Path]) -> None:
    for wav in wavs:
        wav.unlink(missing_ok=True)
    for path in source_dir.glob('*_chunk.json'):
        # Only metadata whose WAV is gone (resumed sessions may keep newer ones).
        try:
            wav_name = Path(json.loads(path.read_text())['file_path']).name
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not (source_dir / wav_name).exists():
            path.unlink(missing_ok=True)
