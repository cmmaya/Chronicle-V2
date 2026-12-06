"""How much disk Chronicle's data folder uses, split by category (BU171).

Pure filesystem walk, no Qt: the Settings page runs :func:`total_usage` on a
worker thread so opening the page never waits on a large folder.

Layout counted (relative to the data folder):

- ``sessions/*/audio/**``        -> audio
- ``sessions/*/screenshots/**``  -> screenshots
- anything else under ``sessions/`` (attached documents, transcripts, notes) -> documents
- ``chronicle.db`` and its ``-wal`` / ``-shm`` / ``-journal`` siblings -> database
- ``models/**``                  -> models

Missing folders count as 0; unreadable files are skipped.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ("audio", "screenshots", "documents", "database", "models")


@dataclass
class Usage:
    audio: int = 0
    screenshots: int = 0
    documents: int = 0
    database: int = 0
    models: int = 0

    @property
    def total(self) -> int:
        return sum(getattr(self, name) for name in CATEGORIES)


def _tree_size(root: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(root, onerror=lambda _e: None):
        for name in files:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size if path.is_file() else 0
    except OSError:
        return 0


def total_usage(data_dir) -> Usage:
    """Bytes used under ``data_dir``, split into :data:`CATEGORIES`."""
    root = Path(data_dir)
    usage = Usage()
    sessions = root / "sessions"
    if sessions.is_dir():
        sessions_total = _tree_size(sessions)
        try:
            session_dirs = [p for p in sessions.iterdir() if p.is_dir()]
        except OSError:
            session_dirs = []
        for session in session_dirs:
            usage.audio += _tree_size(session / "audio")
            usage.screenshots += _tree_size(session / "screenshots")
        usage.documents = max(0, sessions_total - usage.audio - usage.screenshots)
    for suffix in ("", "-wal", "-shm", "-journal"):
        usage.database += _file_size(root / f"chronicle.db{suffix}")
    usage.models = _tree_size(root / "models")
    return usage


def format_bytes(size: int) -> str:
    """``1288490188`` -> ``"1.2 GB"``."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} bytes" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"
