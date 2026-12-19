"""The one place that reads and writes ``preferences.json`` (BU269).

Writes are serialized by a process-wide lock, re-read the file and merge the
changed keys, and land atomically (temp file + fsync + rename). A file that
exists but cannot be read is never overwritten: a ``.bad-<timestamp>`` copy is
kept and :class:`PreferencesError` is raised, so one bad read can no longer
wipe every setting.

Every function takes an optional ``at`` path for callers (and test harnesses)
that point somewhere other than :func:`path`.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Optional, Union

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_warned: set = set()

PathLike = Union[str, Path, None]


class PreferencesError(OSError):
    """The preferences file exists but could not be read; nothing was written."""


def path() -> Path:
    from . import paths
    return paths.preferences_path()


def _resolve(at: PathLike) -> Path:
    return Path(at) if at else path()


def _warn_once(target: Path, message: str) -> None:
    key = (str(target), message)
    if key not in _warned:
        _warned.add(key)
        logger.warning(message)


def _load(target: Path) -> Optional[dict]:
    """The stored dict, {} if missing, or None if present but unreadable."""
    try:
        with open(target, "r", encoding="utf-8") as f:
            loaded = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        _warn_once(target, f"Could not read {target} ({exc}); using defaults")
        return None
    if not isinstance(loaded, dict):
        _warn_once(target, f"{target} is not a JSON object; using defaults")
        return None
    return loaded


def read(at: PathLike = None) -> dict:
    """All preferences; {} when the file is missing or invalid."""
    target = _resolve(at)
    with _lock:
        loaded = _load(target)
    return loaded if loaded is not None else {}


def get(key: str, default: Any = None, at: PathLike = None) -> Any:
    return read(at).get(key, default)


def _write(target: Path, prefs: dict) -> None:
    directory = str(target.parent) if str(target.parent) else "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".preferences-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _refuse(target: Path) -> None:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.bad-{stamp}")
    try:
        if not backup.exists():
            shutil.copy2(target, backup)
    except OSError as exc:
        logger.error("Could not keep a copy of %s: %s", target, exc)
    logger.error("Not saving preferences: %s is unreadable (copy kept at %s)", target, backup)
    raise PreferencesError(f"{target} is unreadable; not overwriting it")


def update(at: PathLike = None, /, **changes: Any) -> dict:
    """Merge ``changes`` into the file (``None`` removes a key); returns the result."""
    target = _resolve(at)
    with _lock:
        prefs = _load(target)
        if prefs is None:
            _refuse(target)
        for key, value in changes.items():
            if value is None:
                prefs.pop(key, None)
            else:
                prefs[key] = value
        _write(target, prefs)
        return prefs


def replace_all(prefs: dict, at: PathLike = None) -> None:
    """Write the whole dict (the settings dialog's full save)."""
    target = _resolve(at)
    with _lock:
        _write(target, dict(prefs))
