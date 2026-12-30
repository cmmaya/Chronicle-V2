"""Suggest an existing folder from a meeting title and its local history."""

from datetime import datetime
import re


def name_stem(name):
    """Ignore punctuation, casing and trailing occurrence numbers."""
    words = re.findall(r"[^\W_]+", name.casefold())
    if words and words[-1].isdigit():
        words.pop()
    return " ".join(words)


def suggest_folder(name, start, folders, history, *, source=None, series=None):
    """Return the strongest unambiguous folder ID for an unfiled meeting.

    History rows use the session start timestamp and may include explicit
    source and series keys. A shared source or weekly slot alone is weak.
    """
    stem = name_stem(name)
    slot = start.weekday(), start.hour
    scores = {folder["id"]: 0 for folder in folders}
    for folder in folders:
        folder_name = name_stem(folder["name"])
        if folder_name and stem == folder_name:
            scores[folder["id"]] = 8
        elif folder_name and stem.startswith(folder_name + " "):
            scores[folder["id"]] = 6

    for session in history:
        folder_id = session.get("folder_id")
        if folder_id not in scores:
            continue
        when = datetime.fromtimestamp(session["start_time"], tz=start.tzinfo)
        if when >= start or session.get("status") == "prepared":
            continue
        score = 5 * bool(stem and name_stem(session["name"]) == stem)
        score += 2 * ((when.weekday(), when.hour) == slot)
        score += 2 * bool(source and session.get("source") == source)
        score += 10 * bool(series and session.get("series") == series)
        scores[folder_id] = max(scores[folder_id], score)

    best_score = max(scores.values(), default=0)
    if best_score < 5:
        return None
    best = [folder_id for folder_id, score in scores.items() if score == best_score]
    return best[0] if len(best) == 1 else None


def calendar_clues(provider, account, occurrence):
    """Derive calendar identity and Google's recurring occurrence series."""
    calendar, separator, event_id = (occurrence or "").rpartition(":")
    if not separator:
        return None, None
    source = provider, account, calendar
    recurring = re.fullmatch(r"(.+)_\d{8}(?:T\d{6}Z)?", event_id) if provider == "google" else None
    return source, (*source, recurring[1]) if recurring else None


def suggest_calendar_folder(db, occurrence, start):
    """Use saved calendar identities alongside title and time clues."""
    linked = db.get_calendar_session(*occurrence.identity)
    if linked and (linked.get("folder_id") is not None or linked["status"] != "prepared"):
        return None
    source, series = calendar_clues(*occurrence.identity)
    history = []
    for session in db.list_sessions():
        if session.get("folder_id") is None:
            continue
        old_source, old_series = calendar_clues(
            session.get("calendar_provider"), session.get("calendar_account"),
            session.get("calendar_occurrence"),
        )
        history.append(dict(session, source=old_source, series=old_series))
    folder_id = suggest_folder(occurrence.name, start, db.list_folders(), history,
                               source=source, series=series)
    return db.get_folder(folder_id) if folder_id is not None else None
