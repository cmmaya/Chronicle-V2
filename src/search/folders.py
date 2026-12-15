"""Folder membership and keyword search shared by desktop search and chat."""


def folder_names(folders, folder_ids):
    names = {folder["id"]: folder["name"] for folder in folders}
    return [names.get(folder_id, "Deleted folder") for folder_id in folder_ids]


def folder_session_ids(db, folder_ids):
    return {
        session["id"]
        for folder_id in dict.fromkeys(folder_ids)
        if folder_id is not None
        for session in db.list_sessions(folder_id=folder_id)
    }


def keyword_rows(db, query, limits, folder_ids=None):
    if folder_ids is None:
        return (
            db.search_transcripts(query, limit=limits["transcript"]),
            db.search_summaries(query, limit=limits["summary"]),
            db.search_conversations(query, limit=limits["chat"]),
        )

    folder_ids = tuple(dict.fromkeys(fid for fid in folder_ids if fid is not None))
    allowed = folder_session_ids(db, folder_ids)
    if not allowed:
        return [], [], []

    def merge(search, kind, date_key, unique_key):
        rows = (
            row
            for folder_id in dict.fromkeys(folder_ids)
            for row in search(query, limit=limits[kind], folder_id=folder_id)
            if row["session_id"] in allowed
        )
        seen = set()
        results = []
        for row in sorted(rows, key=lambda row: (row[date_key] or 0, row["id"]),
                          reverse=True):
            key = row[unique_key]
            if key not in seen:
                seen.add(key)
                results.append(row)
                if len(results) == limits[kind]:
                    break
        return results

    return (
        merge(db.search_transcripts, "transcript", "timestamp", "id"),
        merge(db.search_summaries, "summary", "created_at", "session_id"),
        scoped_chats(db, query, folder_ids, limits["chat"]),
    )


def scoped_chats(db, query, folder_ids, limit):
    """Find matching session-linked chats before applying the display limit."""
    patterns = db._like_terms(query)
    if not patterns:
        return []
    folders = ",".join("?" for _ in folder_ids)
    matches_all = " AND ".join(
        "(c.title LIKE ? ESCAPE '\\' OR EXISTS ("
        "SELECT 1 FROM assistant_messages m WHERE m.conversation_id = c.id "
        "AND m.content LIKE ? ESCAPE '\\'))" for _ in patterns
    )
    matches_any = " OR ".join("content LIKE ? ESCAPE '\\'" for _ in patterns)
    params = [pattern for pattern in patterns for _ in range(2)]
    chats = db.connection.execute(f"""
        SELECT c.* FROM assistant_conversations c JOIN sessions s ON s.id = c.session_id
        WHERE s.folder_id IN ({folders}) AND {matches_all}
        ORDER BY c.updated_at DESC, c.id DESC LIMIT ?
    """, (*folder_ids, *params, limit)).fetchall()
    results = []
    for chat in chats:
        matches = db.connection.execute(f"""
            SELECT content FROM assistant_messages
            WHERE conversation_id = ? AND ({matches_any})
            ORDER BY timestamp, id
        """, (chat["id"], *patterns)).fetchall()
        snippet = (matches[0]["content"] if matches else chat["title"] or "").strip()
        results.append(dict(chat, match_count=len(matches),
                            snippet=snippet[:160].rstrip() + "…" if len(snippet) > 160 else snippet))
    return results
