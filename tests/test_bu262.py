"""Header session suggestions and navigation through the existing workspace."""
import os
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from src.app import theme
from test_bu224 import app, host


@pytest.fixture
def search(host, app):
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1200, 850)
    host._show_workspace("chat")
    host.question_input.setFocus()
    app.processEvents()
    return host.session_search_input, host._session_completer.popup()


def create_sessions(host, names):
    db = host.session_manager.db
    ids = [
        db.create_session(name, datetime(2026, 12, day, 11, 6))
        for day, name in names
    ]
    host._refresh_session_completer()
    return ids


def suggestion_ids(popup):
    model = popup.model()
    return [model.index(row, 0).data(Qt.UserRole) for row in range(model.rowCount())]


def test_empty_recent_results_and_case_insensitive_query(host, search):
    field, popup = search
    dates = [(4, "Planning"), (1, "Archive"), (7, "Design"), (2, "Planning"),
             (6, "Zebra"), (3, "Roadmap"), (5, "Apple")]
    ids = create_sessions(host, dates)
    QTest.mouseClick(field, Qt.LeftButton)
    assert popup.isVisible()
    recent = [ids[i] for i in (2, 4, 6, 0, 5)]
    assert suggestion_ids(popup) == recent

    QTest.keyClicks(field, "pLaN")
    assert suggestion_ids(popup) == [ids[0], ids[3]]
    QTest.keyClicks(field, "bogus")
    assert not popup.isVisible()
    QTest.keyClick(field, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(field, Qt.Key_Backspace)
    assert popup.isVisible()
    assert suggestion_ids(popup) == recent


def test_tab_focus_opens_recent_and_rows_follow_larger_type(host, search):
    field, popup = search
    long_name = "Long title " * 30
    session_id, = create_sessions(host, [(1, long_name)])
    font = field.font()
    font.setPixelSize(29)
    field.setStyleSheet(theme.NATIVE_QSS + "QLineEdit { font-size: 29px; }")
    field.setFont(font)
    field.setFocus(Qt.TabFocusReason)
    assert popup.isVisible()
    assert suggestion_ids(popup) == [session_id]
    index = popup.model().index(0, 0)
    assert index.data(Qt.ToolTipRole).startswith(long_name)
    assert popup.sizeHintForRow(0) >= field.fontMetrics().height() + 16


def test_keyboard_and_mouse_use_ids_for_identical_labels(host, search):
    field, popup = search
    first, second = create_sessions(host, [(6, "Duplicate"), (6, "Duplicate")])
    QTest.mouseClick(field, Qt.LeftButton)
    rows = suggestion_ids(popup)
    assert set(rows) == {first, second}

    QTest.keyClick(field, Qt.Key_Down)
    QTest.keyClick(field, Qt.Key_Down)
    QTest.keyClick(field, Qt.Key_Up)
    assert popup.currentIndex().row() == 0
    QTest.keyClick(field, Qt.Key_Return)
    assert not popup.isVisible()
    assert host._scoped_session_id() == rows[0]
    assert field.text() == "Duplicate"

    QTest.mouseClick(field, Qt.LeftButton)
    assert popup.isVisible()
    QTest.keyClick(field, Qt.Key_Escape)
    assert not popup.isVisible()
    assert host._scoped_session_id() == rows[0]

    QTest.mouseClick(field, Qt.LeftButton)
    second_row = popup.visualRect(popup.model().index(1, 0))
    QTest.mouseClick(popup.viewport(), Qt.LeftButton, pos=second_row.center())
    assert not popup.isVisible()
    assert host._scoped_session_id() == rows[1]


def test_header_opens_sessions_workspace_and_preserves_chat(host, search):
    field, popup = search
    QTest.mouseClick(field, Qt.LeftButton)
    assert not popup.isVisible()
    host.question_input.setPlainText("Unsent draft")
    QTest.mouseClick(host.session_search_button, Qt.LeftButton)
    assert host.workspace_stack.currentWidget() is host.sessions_explorer
    host._show_workspace("chat")
    assert host.question_input.toPlainText() == "Unsent draft"


@pytest.mark.skipif(not os.getenv("BU262_CAPTURE"), reason="opt-in screenshot capture")
def test_capture_suggestions(app, host, search):
    field, popup = search
    create_sessions(host, [
        (4, "Architecture review and next release milestones"),
        (3, "Seminar on human-computer interaction"),
        (2, "Monday product planning"),
        (1, "Research notes and open questions"),
        (5, "Design review – dashboard navigation"),
    ])
    QTest.mouseClick(field, Qt.LeftButton)
    QTest.keyClick(field, Qt.Key_Down)
    QTest.qWait(50)
    app.processEvents()
    assert popup.isVisible()
    assert popup.sizeHintForRow(0) >= 38
    output = Path(os.environ["BU262_CAPTURE"])
    output.mkdir(parents=True, exist_ok=True)
    assert popup.grab().save(str(output / f"{theme.active()}-suggestions.png"))
