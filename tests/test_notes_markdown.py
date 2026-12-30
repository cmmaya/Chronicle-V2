"""Live Markdown notes, screenshots into notes, and Wayland region capture."""
from datetime import datetime
import os
import stat
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.app.markdown_editor import OBJECT, MarkdownEditor, parse_inline
from src.app.notepad import SessionNotepad
from src.screenshots import system_capture
from src.storage.database import Database


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editor(app):
    widget = MarkdownEditor()
    widget.resize(420, 500)
    widget.show()
    QTest.qWaitForWindowExposed(widget)
    yield widget
    widget.close()


@pytest.fixture
def png(tmp_path):
    image = QImage(1200, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("teal"))
    path = tmp_path / "shot one.png"
    image.save(str(path))
    return str(path)


def wait_until(condition, timeout_ms=3000):
    deadline = time.monotonic() + timeout_ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert condition()


LINES = [
    "# Title", "### Small", "Some **bold**, *italic*, `code`, ~~gone~~ and [a link](https://x.org)",
    "- one", "  - nested", "- two", "1. first", "2. second", "- [ ] open task", "- [x] done task",
    "> quoted", "---", "2 * 3 * 4 and my_file_name stay literal", "",
]


def test_markdown_round_trips_and_hides_syntax(editor):
    editor.set_markdown(LINES)
    assert editor.markdown_lines() == LINES
    first = editor.document().firstBlock()
    assert first.text() == "Title" and first.blockFormat().headingLevel() == 1
    inline = first.next().next()
    assert inline.text() == "Some bold, italic, code, gone and a link"
    assert inline.next().textList() is not None and inline.next().text() == "one"


def test_parse_inline_does_not_eat_lone_markers():
    assert [s.text for s in parse_inline("**bold*")] == ["**bold*"]
    assert [(s.text, set(s.marks)) for s in parse_inline("a **b *c* d**")] == [
        ("a ", set()), ("b ", {"bold"}), ("c", {"bold", "italic"}), (" d", {"bold"})]


def test_typing_renders_headings_lists_and_inline(editor):
    editor.set_markdown([""])
    editor.setFocus()
    QTest.keyClicks(editor, "## Plan for **Friday**")
    block = editor.document().firstBlock()
    assert block.text() == "Plan for Friday"
    assert block.blockFormat().headingLevel() == 2
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "- buy milk")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "call Ada")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClick(editor, Qt.Key.Key_Return)  # empty item leaves the list
    QTest.keyClicks(editor, "done")
    assert editor.markdown_lines() == [
        "## Plan for **Friday**", "- buy milk", "- call Ada", "done"]


def test_backspace_at_line_start_turns_it_back_into_a_paragraph(editor):
    editor.set_markdown(["# Heading"])
    editor.setFocus()
    QTest.keyClick(editor, Qt.Key.Key_Home)
    QTest.keyClick(editor, Qt.Key.Key_Backspace)
    assert editor.markdown_lines() == ["Heading"]


def test_tab_nests_list_items(editor):
    editor.set_markdown(["- a", "- b"])
    editor.setFocus()
    QTest.keyClick(editor, Qt.Key.Key_Tab)
    assert editor.markdown_lines() == ["- a", "  - b"]


def test_checkbox_click_toggles_and_reports_change(editor):
    editor.set_markdown(["- [ ] task"])
    changed = []
    editor.structure_changed.connect(lambda: changed.append(True))
    start = editor.cursorRect(QTextCursor(editor.document().firstBlock()))
    QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(start.left() - 8, start.center().y()))
    assert editor.markdown_lines() == ["- [x] task"] and changed


def test_image_is_centred_scaled_and_stored_as_markdown(editor, png):
    editor.set_markdown(["before", f"![Slide]({png})"])
    block = editor.document().firstBlock().next()
    assert block.text() == OBJECT
    assert block.blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter
    QTest.qWait(50)
    assert block.layout().boundingRect().height() < 600  # scaled down to the width
    assert editor.markdown_lines()[1] == f"![Slide](<{png}>)"


def test_missing_image_keeps_markdown_visible(editor, tmp_path):
    line = f"![x]({tmp_path / 'gone.png'})"
    editor.set_markdown([line])
    assert editor.markdown_lines() == [line]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONICLE_DATA_DIR", str(tmp_path / "data"))
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


class _FakeGrabber(system_capture.RegionGrabber):
    image = None

    def start(self):
        self.captured.emit(self.image)


def test_notes_screenshot_is_saved_and_inserted(app, db, monkeypatch, tmp_path):
    session_id = db.create_session("Lecture", datetime.now())
    image = QImage(300, 120, QImage.Format.Format_RGB32)
    image.fill(QColor("orange"))
    _FakeGrabber.image = image
    monkeypatch.setattr(system_capture, "RegionGrabber", _FakeGrabber)
    notes = SessionNotepad(db)
    notes.resize(420, 400)
    notes.show()
    notes.set_session(session_id)
    wait_until(notes.editor.isEnabled)
    assert notes.screenshot_button.isEnabled()
    saved = []
    notes.screenshot_saved.connect(saved.append)
    assert notes.capture_screenshot()
    wait_until(lambda: saved)
    notes.flush()
    wait_until(lambda: any("![" in row["text"] for row in db.get_session_notes(session_id)))
    path = db.connection.execute("SELECT filepath FROM screenshots WHERE session_id = ?",
                                 (session_id,)).fetchone()[0]
    assert os.path.exists(path) and str(tmp_path / "data") in path
    assert any(path in row["text"] for row in db.get_session_notes(session_id))
    notes.prepare_close(lambda: None)


def _script(folder, name, body):
    path = folder / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.mark.skipif(os.name == "nt", reason="shell scripts stand in for grim and slurp")
def test_wayland_capture_uses_slurp_then_grim(app, tmp_path, monkeypatch, png):
    tools = tmp_path / "bin"
    tools.mkdir()
    # Like real slurp, read stdin to the end first: it must be empty, not an open pipe.
    _script(tools, "slurp", "cat > /dev/null\necho '10,20 30x40'\n")
    _script(tools, "grim", f"echo \"$@\" > '{tmp_path}/args'\ncat '{png}'\n")
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    monkeypatch.setattr(system_capture, "is_wayland", lambda: True)
    image = system_capture.grab_region_blocking()
    assert image is not None and image.width() == 1200
    assert (tmp_path / "args").read_text().split() == ["-g", "10,20", "30x40", "-t", "png", "-"]


def test_wayland_capture_cancel_and_missing_tools(app, tmp_path, monkeypatch):
    tools = tmp_path / "bin"
    tools.mkdir()
    _script(tools, "slurp", "exit 1\n")
    _script(tools, "grim", "exit 0\n")
    monkeypatch.setattr(system_capture, "is_wayland", lambda: True)
    monkeypatch.setenv("PATH", str(tools))
    assert system_capture.grab_region_blocking() is None
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    with pytest.raises(RuntimeError, match="grim and slurp"):
        system_capture.grab_region_blocking()



def test_ctrl_plus_minus_changes_notes_text_size_within_limits(app, db):
    notes = SessionNotepad(db)
    notes.set_font_size(12)
    notes.editor.setEnabled(True)
    requested = []
    notes.font_size_requested.connect(requested.append)
    ctrl = Qt.KeyboardModifier.ControlModifier
    QTest.keyClick(notes.editor, Qt.Key.Key_Equal, ctrl)
    QTest.keyClick(notes.editor, Qt.Key.Key_Plus, ctrl | Qt.KeyboardModifier.ShiftModifier)
    assert notes.font_size() == 14 and requested == [13, 14]
    for _ in range(20):
        QTest.keyClick(notes.editor, Qt.Key.Key_Minus, ctrl)
    assert notes.font_size() == SessionNotepad.MIN_FONT_SIZE
    for _ in range(40):
        notes.step_font_size(1)
    assert notes.font_size() == SessionNotepad.MAX_FONT_SIZE
    assert notes.editor.toPlainText() == ""  # the keys typed nothing


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for slurp")
def test_wayland_capture_can_be_cancelled(app, tmp_path, monkeypatch):
    tools = tmp_path / "bin"
    tools.mkdir()
    _script(tools, "slurp", "sleep 30\n")
    _script(tools, "grim", "exit 0\n")
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    monkeypatch.setattr(system_capture, "is_wayland", lambda: True)
    grabber = system_capture.RegionGrabber()
    cancelled = []
    grabber.cancelled.connect(lambda: cancelled.append(True))
    grabber.start()
    wait_until(lambda: grabber._process.state() == grabber._process.ProcessState.Running)
    grabber.cancel()
    assert cancelled == [True]
