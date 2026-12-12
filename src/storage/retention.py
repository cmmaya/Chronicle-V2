"""Opt-in retention for stopped sessions' local audio."""

from datetime import datetime
from pathlib import Path

from ..audio.session_audio import list_segments
from .usage import _tree_size

PREFERENCE = "audio_retention"
DEFAULT = "forever"
POLICIES = {
    DEFAULT: ("Forever", None),
    "90_days": ("90 days", 90),
    "30_days": ("30 days", 30),
    "7_days": ("7 days", 7),
    "transcribed": ("Delete once transcribed", 0),
}


def normalize(policy):
    return policy if isinstance(policy, str) and policy in POLICIES else DEFAULT


def is_stricter(new, old):
    return list(POLICIES).index(new) > list(POLICIES).index(old)


def eligible(session, policy, now: datetime):
    days = POLICIES[normalize(policy)][1]
    if (days is None or not session or session["status"] not in ("stopped", "completed")
            or session["transcription_status"] != "transcribed" or session.get("needs_finalize")
            or session.get("diarization_status") == "running" or session.get("keep_audio")
            or session.get("origin") == "text" or session.get("audio_removed_at")):
        return False
    ended = session.get("end_time") or session["start_time"]
    return days == 0 or ended <= now.timestamp() - days * 86400


def sessions_to_clean(db, policy, now: datetime):
    """Return stopped, transcribed sessions eligible under the given policy."""
    if normalize(policy) == DEFAULT:
        return []
    return [row for row in db.list_sessions_with_flags()
            if row["has_transcripts"] and eligible(row, policy, now)]


def audio_ready(db, session_id: int, folder: Path) -> bool:
    """Check coverage because a session's status can reflect a partial transcript."""
    audio = folder / "audio"
    if folder.is_symlink() or audio.is_symlink() or not audio.is_dir():
        return False
    files, legacy = db.get_transcribed_chunk_keys(session_id)
    found = False
    for source, directory in (("microphone", "mic"), ("system", "system")):
        segments = list_segments(folder, source)
        recognized = {segment.path for segment in segments}
        if (any(path not in recognized for path in (audio / directory).glob("*.wav"))
                or ((audio / f"{directory}.opus").exists()
                    and audio / f"{directory}.opus" not in recognized)):
            return False
        for segment in segments:
            found = True
            stamp = int(segment.start.timestamp())
            if segment.key not in files and (source, stamp) not in legacy:
                return False
    return found


def preview(db, policy, now, session_path):
    """Estimate space that the policy can reclaim from current sessions."""
    size = 0
    for row in sessions_to_clean(db, policy, now):
        folder = session_path(row["id"])
        if audio_ready(db, row["id"], folder):
            size += _tree_size(folder / "audio")
    return size
