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


@dataclass(frozen=True)
class SessionUsage:
    id: int
    name: str
    start_time: int
    end_time: int | None
    folder: Path
    usage: Usage


def per_session(db, data_dir) -> list[SessionUsage]:
    """Measure each session's files. Database storage is counted separately."""
    sessions = Path(data_dir) / "sessions"
    result = []
    for row in db.list_sessions():
        folder = sessions / f"session_{row['id']:03d}"
        sizes = Usage()
        if not sessions.is_symlink() and not folder.is_symlink():
            for dirpath, _dirs, files in os.walk(folder):
                parts = Path(dirpath).relative_to(folder).parts
                category = parts[0] if parts and parts[0] in ("audio", "screenshots") else "documents"
                for name in files:
                    size = getattr(sizes, category)
                    try:
                        size += os.lstat(Path(dirpath) / name).st_size
                    except OSError:
                        continue
                    setattr(sizes, category, size)
        result.append(SessionUsage(row["id"], row["name"], row["start_time"],
                                   row.get("end_time"), folder, sizes))
    return result


def _cleanup_eligible(manager, item, row, remove):
    from datetime import datetime
    from . import retention

    audio = item.folder / "audio"
    if (not row or row["status"] not in ("stopped", "completed")
            or row.get("end_time") != item.end_time or row.get("needs_finalize")
            or row.get("transcription_status") == "transcribing"
            or row.get("audio_removed_at") or manager.is_diarizing(item.id)
            or item.folder.parent.is_symlink() or item.folder.is_symlink()
            or audio.is_symlink() or not audio.is_dir()):
        return False
    if remove:
        return (retention.eligible(row, "transcribed", datetime.now())
                and manager.db.has_transcripts(item.id))
    return not any(path.is_symlink() for path in audio.iterdir())


def cleanup_candidates(manager, items, remove):
    """Find the sessions that can be shown in a cleanup confirmation."""
    from ..audio import compactor
    from . import retention

    candidates = []
    for item in items:
        if not item.usage.audio or not _cleanup_eligible(
                manager, item, manager.db.get_session(item.id), remove):
            continue
        if remove:
            ready = retention.audio_ready(manager.db, item.id, item.folder)
        else:
            ready = compactor.has_wav_chunks(item.folder)
        if ready:
            candidates.append(item)
    return candidates


def clean_session_audio(manager, item, remove):
    """Run a confirmed action on the session job queue, rechecking eligibility."""
    from datetime import datetime
    from . import retention

    audio = item.folder / "audio"
    staged = item.folder / ".audio-retention"
    if remove and not retention.audio_ready(manager.db, item.id, item.folder):
        return False
    with manager._retention_lock:
        if (not _cleanup_eligible(manager, item, manager.db.get_session(item.id), remove)
                or item.id in manager._reclaiming_audio):
            return False
        if remove:
            if staged.exists() or staged.is_symlink():
                return False
            audio.rename(staged)
            try:
                manager.db.update_session(item.id, audio_removed_at=int(datetime.now().timestamp()))
            except Exception:
                staged.rename(audio)
                raise
        # The same guard used by retention prevents resume during compaction
        # and between staging and the retention reclaimer taking over.
        manager._reclaiming_audio.add(item.id)
    try:
        if not remove:
            result = manager.compact_session_audio(item.id)
            if result.errors:
                raise OSError("Some audio could not be compressed")
            return result.compacted or _tree_size(audio) < item.usage.audio
        manager._reclaim_staged_audio(item.id)
        if staged.exists():
            raise OSError("Could not reclaim staged audio")
        return True
    finally:
        with manager._retention_lock:
            manager._reclaiming_audio.discard(item.id)
        if remove and manager._audio_removed_callback:
            manager._audio_removed_callback()
