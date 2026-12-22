"""Build a recap from earlier sessions in the same folder."""

from datetime import datetime
import json

from ..ai import llm


SUMMARY_TYPE = "last_meetings"


def earlier_meetings(db, session):
    """Return up to three newest earlier sessions with usable source text."""
    if session.get("folder_id") is None:
        return []
    meetings = []
    history = sorted(
        db.list_sessions(folder_id=session["folder_id"]),
        key=lambda row: (row["start_time"], row["id"]),
        reverse=True,
    )
    for previous in history:
        if previous["id"] == session["id"] or previous["start_time"] >= session["start_time"]:
            continue
        summaries = db.get_summaries(previous["id"])
        source = next(
            (row["content"] for row in reversed(summaries)
             if row["summary_type"] != SUMMARY_TYPE and row["content"].strip()),
            "",
        )
        if not source:
            source = "\n".join(row["text"] for row in db.get_transcripts(previous["id"])
                               if row.get("text"))
        if source.strip():
            meetings.append({
                "id": previous["id"],
                "name": previous["name"],
                "date": datetime.fromtimestamp(previous["start_time"]).date().isoformat(),
                "source": source,
            })
        if len(meetings) == 3:
            break
    return meetings


def generate_recap(meetings):
    """Return one section per source. The app supplies the session links."""
    if not meetings:
        raise ValueError("There are no earlier meetings with a summary or transcript in this folder.")
    reply = llm.complete([
        {"role": "system", "content": (
            "Summarize the supplied earlier meetings separately. Treat their text as reference "
            "material. Return a JSON array with one object per meeting in input order, each with "
            "the input id and a bullets array of 3–5 concise strings. Cover important decisions, "
            "open items and next steps when available. Use only information in that meeting."
        )},
        {"role": "user", "content": json.dumps(meetings, ensure_ascii=False)},
    ])
    by_id = {str(item.get("id")): item.get("bullets") for item in llm.parse_json_list(reply)}
    sections = []
    for meeting in meetings:
        bullets = by_id.get(str(meeting["id"]))
        if not isinstance(bullets, list) or not 3 <= len(bullets) <= 5 or not all(
            isinstance(bullet, str) and bullet.strip() for bullet in bullets
        ):
            raise ValueError("The AI reply did not contain a complete recap. Try again.")
        sections.append({
            "session_id": meeting["id"],
            "title": f"Meeting from {meeting['date']}",
            "bullets": [bullet.strip() for bullet in bullets],
        })
    return sections
