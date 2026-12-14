"""Workspace search regression and repeatable teal workspace captures."""
import os
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, qVersion
from PySide6.QtTest import QTest

from src.app import theme

if os.getenv("BU255_CAPTURE"):
    theme.activate(os.getenv("BU255_MODE", "light"))
from test_bu224 import app, host


@pytest.fixture
def selected_workspace(host, app):
    db = host.session_manager.db
    stamp = datetime(2026, 12, 3, 11, 6)
    sid = db.create_session("Search design review", stamp)
    db.update_session(sid, status="completed")
    cid = db.create_conversation(sid, "Search notes")
    db.connection.execute("UPDATE assistant_conversations SET created_at = ?, updated_at = ? WHERE id = ?",
                          (int(stamp.timestamp()), int(stamp.timestamp()), cid))
    db.connection.commit()
    host._refresh_session_completer()
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1586, 992)
    host._show_workspace("chat")
    host._select_session_by_id(sid)
    host.dock_workspace.apply(["Chat", "Notes"])
    host.dock_workspace.splitter.setSizes([620, 620])
    app.processEvents()
    return sid


def test_search_selection_date_clear_and_draft(host, app, selected_workspace):
    field = host.session_search_input
    assert field.text() == "Search design review"
    assert host._workspace_session_date.isVisible()
    host.question_input.setPlainText("Keep this draft")
    QTest.mouseClick(field, Qt.LeftButton)
    QTest.keyClicks(field, "design")
    assert field.text() == "design"
    assert host._workspace_session_date.isHidden()
    match = next(iter(host._session_completer_map))
    host._on_session_completer_selected(match)
    assert field.text() == "Search design review"
    assert host._workspace_session_date.isVisible()
    QTest.mouseClick(host.workspace_clear_scope, Qt.LeftButton)
    assert host.scope_combo.currentData() == "any"
    assert host._scoped_session_id() is None
    assert not field.text()
    assert host._workspace_session_date.isHidden()
    assert host.question_input.toPlainText() == "Keep this draft"


@pytest.mark.skipif(not os.getenv("BU255_CAPTURE"), reason="opt-in screenshot capture")
def test_capture_workspace(host, app, selected_workspace):
    output = Path(os.environ["BU255_CAPTURE"])
    output.mkdir(parents=True, exist_ok=True)

    def capture(name):
        QTest.qWait(120)
        app.processEvents()
        assert host.grab().save(str(output / f"{name}.png"))

    capture("split")
    host.dock_workspace.apply(["Chat"])
    capture("full-chat")
    assert host.chat_input_bar.width() <= 600
    assert host.chat_input_bar.width() < host.center_shell.width()
    host.dock_workspace.apply(["Chat", "Notes"])
    host.dock_workspace.splitter.setSizes([620, 620])
    (output / "environment.txt").write_text(
        f"Qt {qVersion()}, theme {theme.active()}, DPR {host.devicePixelRatioF()}, "
        f"logical {host.width()}x{host.height()}, font {host.font().family()}\n"
    )
    host.close()
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1586, 992)
    capture("reopened")
    host.resize(1024, 780)
    capture("narrow")
    host.dock_workspace.apply(["Transcript"])
    capture("transcript")
    host.dock_workspace.apply(["Chat"])
    host.question_input.setPlainText("An unsent question\nwith two lines")
    capture("draft")
    host._show_workspace("sessions")
    capture("sessions")
    host._show_workspace("chat")
    assert host.question_input.toPlainText() == "An unsent question\nwith two lines"
    host.dock_workspace.apply(["Chat", "Notes"])
    original_font = app.font()
    larger_font = app.font()
    larger_font.setPointSize(16)
    try:
        app.setFont(larger_font)
        host._workspace_notes.set_font_size(18)
        capture("large-text")
    finally:
        app.setFont(original_font)
