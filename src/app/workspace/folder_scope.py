"""Folder selection and the desktop assistant's scoped retrieval."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout,
)

from ...assistant.rag_context_builder import (
    ARCHIVE_SOURCE_TYPES, MAX_ARCHIVE_CHUNKS, archive_session, build_any_session_context, build_routed_session_context,
    rank_query_terms,
)
from ...rag.router import route_sessions
from ...search.folders import folder_session_ids
from ..notepad import NotesAssistantService


def choose_folders(parent, folders, selected):
    """Return checked IDs, or None if the picker is cancelled."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Choose folders")
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Select one or more folders." if folders
                            else "Create a folder in Sessions to use this filter."))
    choices = QListWidget()
    choices.setAccessibleName("Folders to search")
    layout.addWidget(choices)
    for folder in folders:
        item = QListWidgetItem(folder["name"], choices)
        item.setData(Qt.UserRole, folder["id"])
        item.setCheckState(Qt.Checked if folder["id"] in selected else Qt.Unchecked)

    def checked_ids():
        return tuple(choices.item(i).data(Qt.UserRole) for i in range(choices.count())
                     if choices.item(i).checkState() == Qt.Checked)

    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    apply = buttons.button(QDialogButtonBox.Ok)
    apply.setText("Apply")
    apply.setEnabled(bool(checked_ids()))
    choices.itemChanged.connect(lambda _item: apply.setEnabled(bool(checked_ids())))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return checked_ids() if dialog.exec() == QDialog.Accepted else None


class FolderScopeAssistant(NotesAssistantService):
    """Extend the desktop assistant's folder restriction to a union of folders."""

    def _build_messages(self, agent, context, question, conversation_id, *args, **kwargs):
        # An earlier answer may contain evidence from a different scope or from
        # a session that has since moved. Only send freshly retrieved evidence.
        if isinstance(self._folder_id, tuple):
            conversation_id = None
        return super()._build_messages(agent, context, question, conversation_id,
                                       *args, **kwargs)

    def _get_all_sessions_context(self, question, conversation_id=None):
        folder_ids = self._folder_id
        if not isinstance(folder_ids, tuple):
            return super()._get_all_sessions_context(question, conversation_id)

        db = self._db
        folder_ids = tuple(dict.fromkeys(fid for fid in folder_ids if fid is not None))
        allowed = folder_session_ids(db, folder_ids)
        if not allowed:
            return "(The selected folders contain no sessions.)"

        routed = {}
        for folder_id in folder_ids:
            for candidate in route_sessions(db, question, k=5, folder_id=folder_id):
                if candidate.session_id in allowed:
                    routed[candidate.session_id] = candidate
        ranked = sorted(routed.values(), key=lambda candidate: candidate.score, reverse=True)
        ranked = ranked[:5]
        self._last_routed_sessions = [
            {"session_id": row.session_id, "session_name": row.name,
             "start_time": row.start_time, "score": row.score, "reason": row.reason}
            for row in ranked
        ]

        terms = rank_query_terms(db, question)
        archive = {}
        for term in terms["rare"]:
            for folder_id in folder_ids:
                for hit in db.search_rag_fts(
                        term, limit=MAX_ARCHIVE_CHUNKS, terms=[term],
                        source_types=ARCHIVE_SOURCE_TYPES, folder_id=folder_id):
                    if hit["session_id"] in allowed:
                        archive.setdefault(hit["chunk_id"], hit)
        archive = list(archive.values())[:MAX_ARCHIVE_CHUNKS]
        routed_ids = {row.session_id for row in ranked}
        for session_id in dict.fromkeys(hit["session_id"] for hit in archive):
            if session_id not in routed_ids:
                self._last_routed_sessions.append(
                    dict(archive_session(db, session_id), score=0.0, reason="archive match"))

        context = build_routed_session_context(
            db, question, ranked, archive=archive, terms=terms["ranked"])
        if not context.startswith("(No relevant context"):
            return context

        results = {}
        for folder_id in folder_ids:
            for row in self._tools.search_everything(
                    question, limit=30, folder_id=folder_id, source_types=ARCHIVE_SOURCE_TYPES):
                if row.get("session_id") in allowed:
                    results.setdefault(row["chunk_id"], row)
        if results:
            ranked_results = sorted(results.values(), key=lambda row: row["rank"])
            return build_any_session_context(question, ranked_results[:30])
        return "(No relevant context found in the selected folders.)"
