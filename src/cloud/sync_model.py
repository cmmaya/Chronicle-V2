"""Pure conflict rules for Chronicle's local sync records."""

from dataclasses import dataclass
import json
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class FieldVersion:
    """A JSON-compatible value with its own write time and writer identifier."""

    value: Any
    updated_at: float
    writer_id: str


def merge_metadata(
    local: Mapping[str, FieldVersion], incoming: Mapping[str, FieldVersion]
) -> dict[str, FieldVersion]:
    """Merge field versions independently. An explicit None is a field value."""
    merged = dict(local)
    for field, candidate in incoming.items():
        previous = merged.get(field)
        # Equal timestamps use a stable writer tie-break across devices.
        if previous is None or (candidate.updated_at, candidate.writer_id) > (
            previous.updated_at, previous.writer_id
        ):
            merged[field] = candidate
    return merged


def merge_notes(
    local: Iterable[Mapping[str, Any]], incoming: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Keep the latest version of each block, including explicit tombstones.

    Blocks belong to one session. A deletion wins a timestamp tie, and
    canonical JSON resolves ties between otherwise equally recent versions.
    """
    def version(block):
        deleted_at = block.get('deleted_at')
        return (
            max(block['updated_at'], deleted_at or block['updated_at']),
            deleted_at is not None,
            json.dumps(dict(block), sort_keys=True),
        )

    merged = {}
    for blocks in (local, incoming):
        for block in blocks:
            block_id = block['block_id']
            if block_id not in merged or version(block) > version(merged[block_id]):
                merged[block_id] = dict(block)
    return sorted(merged.values(), key=lambda block: (block.get('position', 0), block['block_id']))


def merge_transcripts(
    local: Iterable[Mapping[str, Any]], incoming: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Append unseen UUIDs in input order and keep existing transcript rows."""
    merged = {}
    for rows in (local, incoming):
        for row in rows:
            merged.setdefault(row['uuid'], dict(row))
    return list(merged.values())
