"""Resource benchmark (BU184): replay a stored session through an engine.

    python -m tools.benchmark <session_folder> --mode live|light|cloud
        [--realtime] [--threads N] [--precision full|int8] [--json out.json]

Measures peak memory, average CPU, wall time and the session's storage size so
processing modes can be compared and regressions caught. Developer tool only.

* live  - local Parakeet fed in short windows, like live transcription.
* light - local Parakeet over each stored chunk, back to back, like the
          after-the-meeting batch pass.
* cloud - a cloud engine. It never uploads audio unless you pass
          ``--allow-cloud-upload`` AND a key is configured for ``--engine``.

Needs no audio device. Local modes need no network (models must be installed).
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from src import perf_monitor
from src.audio import session_audio
from src.audio.compactor import SAMPLE_RATE

MODES = ("live", "light", "cloud")
LIVE_WINDOW_SECONDS = 10.0
CLOUD_WINDOW_SECONDS = 30.0
CLOUD_ENGINES = ("groq", "openai", "deepgram")
SAMPLE_INTERVAL = 0.05


class BenchmarkError(Exception):
    """A problem the developer can fix; shown without a traceback."""


class ResourceSampler:
    """Samples this process's memory on a thread; CPU comes from CpuMeter."""

    def __init__(self, interval: float = SAMPLE_INTERVAL):
        self._interval = interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.peak_bytes = 0
        self._meter: Optional[perf_monitor.CpuMeter] = None
        self._started = 0.0
        self.wall_seconds = 0.0
        self.cpu_percent = 0.0

    def _sample(self) -> None:
        self.peak_bytes = max(self.peak_bytes, perf_monitor.memory_bytes() or 0)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self._sample()

    def __enter__(self) -> "ResourceSampler":
        self._sample()
        self._meter = perf_monitor.CpuMeter()
        self._started = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
        self._sample()
        self.wall_seconds = time.monotonic() - self._started
        self.cpu_percent = self._meter.percent() if self._meter else 0.0


def folder_size(path: Path) -> int:
    total = 0
    for item in Path(path).rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def _windows(samples, size: int):
    for start in range(0, len(samples), size):
        yield samples[start:start + size]


def _pieces(session: Path, mode: str):
    """Yield audio pieces (16 kHz mono float32) in the shape the mode uses."""
    window = int((CLOUD_WINDOW_SECONDS if mode == "cloud" else LIVE_WINDOW_SECONDS) * SAMPLE_RATE)
    for source in ("mic", "system"):
        for segment in session_audio.list_segments(session, source):
            samples = segment.read()
            if not len(samples):
                continue
            if mode == "light":
                yield samples
            else:
                yield from _windows(samples, window)


def resolve_cloud_engine(name: Optional[str], allow_upload: bool,
                         key_lookup: Optional[Callable[[str], Optional[str]]] = None) -> Any:
    """The cloud engine, only when the developer explicitly allowed an upload
    and a key exists. Raises BenchmarkError otherwise, before any audio moves."""
    if name not in CLOUD_ENGINES:
        raise BenchmarkError(f"Cloud mode needs --engine {'|'.join(CLOUD_ENGINES)}.")
    if not allow_upload:
        raise BenchmarkError("Cloud mode sends the session's audio to the provider. "
                             "Re-run with --allow-cloud-upload if you really want that.")
    if key_lookup is None:
        from src import secrets
        key_lookup = secrets.get_transcription_key
    if not key_lookup(name):
        raise BenchmarkError(f"No API key is configured for {name}. Add it in Settings first.")
    from src.transcription.engines import get_engine
    return get_engine({"transcription_engine": name})


def local_engine(threads: Optional[int] = None, precision: Optional[str] = None) -> Any:
    from src.transcription import parakeet
    from src.transcription.engines import ParakeetEngine
    model = parakeet.get_shared_engine()
    kwargs = {}
    if threads:
        kwargs["intra_threads"] = threads
    if precision:
        kwargs["quantization"] = None if precision == "full" else precision
    if kwargs:
        model.configure(**kwargs)
    return ParakeetEngine()


def run_benchmark(session_folder, mode: str, engine: Any, *, realtime: bool = False,
                  sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    """Replay the session's audio through ``engine`` and return the metrics."""
    session = Path(session_folder)
    if mode not in MODES:
        raise BenchmarkError(f"Unknown mode {mode!r}; use one of {', '.join(MODES)}.")
    if not session.is_dir():
        raise BenchmarkError(f"Session folder not found: {session}")
    if not session_audio.has_audio(session):
        raise BenchmarkError("This session has no stored audio to replay.")

    audio_seconds = 0.0
    words = 0
    pieces = 0
    with ResourceSampler() as sampler:
        engine.load()
        for samples in _pieces(session, mode):
            began = time.monotonic()
            text = engine.transcribe(samples, SAMPLE_RATE)
            seconds = len(samples) / SAMPLE_RATE
            audio_seconds += seconds
            pieces += 1
            words += len((text or "").split())
            if realtime:
                sleep(max(0.0, seconds - (time.monotonic() - began)))
        engine.unload()
    return {
        "mode": mode,
        "engine": getattr(engine, "name", "unknown"),
        "realtime": realtime,
        "audio_seconds": round(audio_seconds, 2),
        "pieces": pieces,
        "words": words,
        "wall_seconds": round(sampler.wall_seconds, 3),
        "realtime_factor": round(sampler.wall_seconds / audio_seconds, 3) if audio_seconds else None,
        "peak_rss_mb": round(sampler.peak_bytes / 1024 ** 2, 1),
        "avg_cpu_percent": round(sampler.cpu_percent, 1),
        "storage_bytes": folder_size(session),
        "audio_storage_bytes": folder_size(session / "audio"),
    }


def format_table(result: Dict[str, Any]) -> str:
    rows = [
        ("Mode", result["mode"]),
        ("Engine", result["engine"]),
        ("Audio replayed", f"{result['audio_seconds']:.1f} s in {result['pieces']} pieces"),
        ("Wall time", f"{result['wall_seconds']:.2f} s"
                      + (f" ({result['realtime_factor']}x real time)" if result["realtime_factor"] else "")),
        ("Peak memory", f"{result['peak_rss_mb']:.0f} MB"),
        ("Average CPU", f"{result['avg_cpu_percent']:.0f}% of one core"),
        ("Words produced", str(result["words"])),
        ("Session on disk", f"{result['storage_bytes'] / 1024 ** 2:.1f} MB "
                            f"(audio {result['audio_storage_bytes'] / 1024 ** 2:.1f} MB)"),
    ]
    width = max(len(label) for label, _ in rows)
    return "\n".join(f"{label:<{width}}  {value}" for label, value in rows)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.benchmark", description=__doc__.split("\n\n")[0])
    parser.add_argument("session_folder")
    parser.add_argument("--mode", choices=MODES, default="light")
    parser.add_argument("--realtime", action="store_true", help="pace the replay at real-time speed")
    parser.add_argument("--threads", type=int, help="Parakeet CPU threads (local modes)")
    parser.add_argument("--precision", choices=("full", "int8"), help="Parakeet precision (local modes)")
    parser.add_argument("--engine", choices=CLOUD_ENGINES, help="cloud provider (cloud mode)")
    parser.add_argument("--allow-cloud-upload", action="store_true",
                        help="permit cloud mode to send the session's audio to the provider")
    parser.add_argument("--json", dest="json_path", help="where to write the JSON result "
                        "(default: benchmark_<mode>.json in the current folder)")
    args = parser.parse_args(argv)
    try:
        engine = (resolve_cloud_engine(args.engine, args.allow_cloud_upload) if args.mode == "cloud"
                  else local_engine(args.threads, args.precision))
        result = run_benchmark(args.session_folder, args.mode, engine, realtime=args.realtime)
    except BenchmarkError as exc:
        print(f"Benchmark stopped: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - plain-language failure, no traceback
        print(f"Benchmark failed: {exc}. Check that the speech model is installed "
              "(python -m src.model_manager).", file=sys.stderr)
        return 1
    print(format_table(result))
    out = Path(args.json_path or f"benchmark_{args.mode}.json")
    out.write_text(json.dumps(result, indent=2))
    print(f"\nSaved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
