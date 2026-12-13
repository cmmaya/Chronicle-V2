"""Folder search, assistant retrieval and scope controls."""
from datetime import datetime
from types import SimpleNamespace

import pytest

from src.app import window
from src.app.workspace import folder_scope
from src.search.folders import keyword_rows
from src.storage.database import Database
from test_bu224 import app, host


LIMITS = {"transcript": 10, "summary": 10, "chat": 10}


@pytest.fixture
def library(tmp_path):
    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    folders = [db.create_folder(name) for name in ("Lectures", "Work", "Empty")]
    sessions = []
    for i, folder in enumerate([*folders[:2], None]):
        sid = db.create_session(f"Session {i}", datetime.now())
        db.set_session_folder(sid, folder)
        db.add_transcript(sid, datetime.now(), f"keyword transcript {i}", "microphone")
        db.add_summary(sid, "overview", f"keyword summary {i}", "fixture")
        cid = db.create_conversation(sid, "Review")
        db.add_message(cid, "user", "Find the keyword %_")
        sessions.append(sid)
    db.add_summary(sessions[0], "overview", "keyword replacement", "fixture")
    db.create_conversation(title="Global keyword %_")
    yield db, folders, sessions
    db.disconnect()


def test_keyword_search_is_scoped_before_limits(library):
    db, (lectures, work, empty), (lecture, meeting, unfiled) = library
    transcripts, summaries, chats = keyword_rows(db, "keyword", LIMITS, (lectures,))
    assert [row["session_id"] for row in transcripts] == [lecture]
    assert [row["session_id"] for row in summaries] == [lecture]
    assert [row["session_id"] for row in chats] == [lecture]
    assert keyword_rows(db, "%_", LIMITS, (lectures,))[2][0]["match_count"] == 1

    for rows in keyword_rows(db, "keyword", LIMITS, (lectures, lectures, work)):
        assert sorted(row["session_id"] for row in rows) == [lecture, meeting]
    for selection in ((), (empty,), (None,)):
        assert keyword_rows(db, "keyword", LIMITS, selection) == ([], [], [])

    db.update_folder(work, name="Renamed work")
    assert keyword_rows(db, "keyword", LIMITS, (work,))[0][0]["session_id"] == meeting
    db.delete_folder(work)
    assert keyword_rows(db, "keyword", LIMITS, (work,)) == ([], [], [])
    assert keyword_rows(db, "keyword", LIMITS, (lectures, work))[0][0]["session_id"] == lecture
    assert {row["session_id"] for row in keyword_rows(db, "keyword", LIMITS)[0]} == {
        lecture, meeting, unfiled,
    }


def test_assistant_routes_only_selected_sessions_and_drops_old_history(library, monkeypatch):
    db, (lectures, work, empty), (lecture, meeting, unfiled) = library
    service = folder_scope.FolderScopeAssistant(db)
    calls = []

    def route(_db, _question, *, k, folder_id):
        calls.append(folder_id)
        rows = [*db.list_sessions(folder_id=folder_id), db.get_session(unfiled)]
        return [SimpleNamespace(session_id=row["id"], name=row["name"],
                                start_time=row["start_time"], score=1, reason="match")
                for row in rows]

    monkeypatch.setattr(folder_scope, "route_sessions", route)
    monkeypatch.setattr(folder_scope, "rank_query_terms",
                        lambda *_: {"rare": [], "ranked": ["keyword"]})

    service._folder_id = (lectures, work, lectures)
    text = service._get_all_sessions_context("keyword")
    assert f"[S{lecture}]" in text and f"[S{meeting}]" in text
    assert f"[S{unfiled}]" not in text
    assert calls == [lectures, work]
    assert {row["session_id"] for row in service._last_routed_sessions} == {lecture, meeting}

    old_chat = db.create_conversation(unfiled, "Old chat")
    db.add_message(old_chat, "assistant", "Outside folder evidence")
    messages = service._build_messages({"system_instruction": "Answer"}, text,
                                       "keyword", old_chat, True)
    assert all("Outside folder evidence" not in msg["content"] for msg in messages)

    db.delete_folder(work)
    service._folder_id = (work, empty)
    assert "no sessions" in service._get_all_sessions_context("keyword")
    assert calls == [lectures, work]


def test_assistant_scope_selection_rename_delete_and_clear(host, monkeypatch):
    db = host.session_manager.db
    first = db.create_folder("First")
    second = db.create_folder("Second")
    monkeypatch.setattr(window, "choose_folders", lambda *_: (first, second))
    combo = host.scope_combo
    index = combo.findData("folders")
    combo.setCurrentIndex(index)
    combo.activated.emit(index)
    assert host._active_folder_scope() == (first, second)
    assert "First, Second" in combo.currentText()
    assert host._read_preferences()["assistant_scope"] == "any"

    db.update_folder(first, name="New name")
    host._on_folders_changed()
    assert "New name, Second" in combo.currentText()

    monkeypatch.setattr(window.QMessageBox, "question", lambda *_: window.QMessageBox.Yes)
    assert host._delete_folder(host, db.get_folder(second))
    assert host._active_folder_scope() == (first, None)
    assert "Deleted folder" in combo.currentText()
    assert db.create_folder("Reused ID") == second
    host._on_folders_changed()
    assert "Deleted folder" in combo.currentText()

    host._clear_scope()
    assert combo.currentData() == "any"
    assert host._active_folder_scope() is None
    assert combo.itemText(index) == "Choose folders…"


def test_cancel_restores_previous_scope(host, monkeypatch):
    monkeypatch.setattr(window, "choose_folders", lambda *_: None)
    combo = host.scope_combo
    combo.setCurrentIndex(combo.findData("any"))
    combo.setCurrentIndex(combo.findData("folders"))
    combo.activated.emit(combo.currentIndex())
    assert combo.currentData() == "any"


def test_search_dialog_apply_and_clear(host, app, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QPushButton

    db = host.session_manager.db
    folder = db.create_folder("Research")
    def submit(_label, work, done):
        done(work(), None)

    monkeypatch.setattr(host.session_manager, "submit_job", submit, raising=False)
    original = host._search_hits
    scopes = []

    def search(query, folder_ids=None):
        scopes.append(folder_ids)
        return original(query, folder_ids)

    monkeypatch.setattr(host, "_search_hits", search)
    monkeypatch.setattr(window, "choose_folders", lambda *_: (folder,))
    observations = []

    def exercise():
        dialog = app.activeModalWidget()
        try:
            query = dialog.findChild(QLineEdit, "SearchQuery")
            select = next(button for button in dialog.findChildren(QPushButton)
                          if button.accessibleName() == "Choose search folders")
            clear = next(button for button in dialog.findChildren(QPushButton)
                         if button.text() == "Clear folder filter")
            query.setText("keyword")
            select.click()
            QTest.qWait(150)
            observations.append((select.text(), clear.isVisible(), scopes[-1:], host._active_folder_scope()))
            clear.click()
            QTest.qWait(150)
            observations.append((select.text(), clear.isVisible(), scopes[-1:], host._active_folder_scope()))
        finally:
            dialog.reject()

    QTimer.singleShot(0, exercise)
    host._open_search_dialog()
    assert observations == [
        ("Folders: Research", True, [(folder,)], (folder,)),
        ("Choose folders…", False, [None], None),
    ]


def test_empty_folder_question_finishes_locally(library, monkeypatch):
    db, (_, _, empty), _ = library
    service = folder_scope.FolderScopeAssistant(db)

    async def unexpected_provider(*_args, **_kwargs):
        pytest.fail("An empty folder must be handled locally")

    monkeypatch.setattr(service, "ask_async", unexpected_provider)
    thread = window.AssistantQueryThread(
        service, "What did we discuss?", None, "any_session",
        None, None, None, folder_id=(empty,),
    )
    answers = []
    thread.finished_signal.connect(answers.append)
    thread.run()
    assert len(answers) == 1
    assert answers[0].success
    assert answers[0].answer == "The selected folders contain no sessions."
