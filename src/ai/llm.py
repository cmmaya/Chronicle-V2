"""One public place to ask the configured AI for text (BU270).

``complete`` sends chat messages through the same routing as summaries
(BU185/186) and turns a ``SummaryError`` into the caller's own error class with
the friendly "Check Settings → AI" message. ``parse_json_list`` reads the JSON
list most feature prompts ask for; ``clock`` formats a timestamp as HH:MM:SS.
"""

import json
from datetime import datetime


def complete(messages, *, error_cls=RuntimeError) -> str:
    """The AI reply text for ``messages``. Blocking; run it off the UI thread."""
    from ..summarization.generator import SummaryError, SummaryGenerator

    try:
        return SummaryGenerator().complete(messages)
    except SummaryError as error:
        raise error_cls(f"Could not reach the AI service. Check Settings → AI. ({error})")


def parse_json_list(reply, *, error_cls=ValueError,
                    retry_hint="The AI reply could not be read. Try again.") -> list:
    """The dicts in the JSON list found between the first '[' and the last ']'.

    Raises ``error_cls(retry_hint)`` when there is no list or it is not valid
    JSON; a JSON value that is not a list gives []."""
    text = (reply or "").strip()
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < start:
        raise error_cls(retry_hint)
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        raise error_cls(retry_hint)
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def clock(timestamp) -> str:
    """A Unix timestamp as local "HH:MM:SS"."""
    return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")
