"""Waveform navigation and continuous reading in both saved Transcript views."""
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QTextCursor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from src.app import theme
from src.app.workspace import playback
from src.app.workspace.transcript import SavedTranscript
from src.audio.compactor import compact_session
from test_bu250 import START, app, chunk, host, setup_overview, tone, wait_for


def fixture_transcript(overview, path, count):
    first = chunk(path, "mic", 0, tone(440))
    assert compact_session(path).compacted
    resume = 35 * (count - 1)
    last = chunk(path, "mic", resume, tone(680))
    for number in range(count):
        start = START + timedelta(seconds=number * 35)
        key = first.name if number == 0 else last.name if number == count - 1 else ""
        overview.db.add_transcript(
            overview.sid, start, f"Transcript entry {number:04d}. " +
            "The speaker explains a detail that can wrap on a narrow screen.",
            "mic" if number % 2 else "system", end_timestamp=start + timedelta(seconds=1),
            audio_file=f"mic/{key}" if key else "",
        )


def view_transcript(host, overview, docked):
    if docked:
        host._show_workspace("chat")
        host._select_session_by_id(overview.sid)
        assert host.dock_workspace.apply(["Chat", "Transcript"])
        return host._dock_playback, host._saved_transcript, host.right_shell
    overview.open_source("Transcript")
    return overview.playback, overview.detail.findChild(SavedTranscript), overview.detail


def seek_click(slider, fraction):
    x = slider.SIDE + round(fraction * (slider.width() - 2 * slider.SIDE))
    QTest.mouseClick(slider, Qt.LeftButton, pos=QPoint(x, slider.height() // 2))


def verify_visible(reader, index):
    number, offset = divmod(index, reader.BLOCK_SIZE)
    browser = reader._browsers[number]
    block = browser.document().findBlockByNumber(offset)
    rect = browser.document().documentLayout().blockBoundingRect(block)
    relative = reader._slots[number].y() + rect.top() - reader.verticalScrollBar().value()
    assert 0 <= relative < reader.viewport().height()
    if rect.height() < reader.viewport().height() - 16:
        assert relative + rect.height() <= reader.viewport().height()
    return browser, block


@pytest.mark.parametrize("docked", [False, True], ids=["expanded", "dock"])
def test_waveform_seeks_far_into_continuous_transcript(host, app, monkeypatch, tmp_path, docked):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    count = 1200
    fixture_transcript(overview, path, count)
    player, reader, pane = view_transcript(host, overview, docked)
    wait_for(lambda: player.seek.isEnabled() and bool(reader._browsers))
    bar = reader.verticalScrollBar()
    assert bar.value() == 0
    assert len(reader.lines) == count
    assert not {"Earlier", "Later"} & {button.text() for button in pane.findChildren(QPushButton)}

    browser = reader._browsers[0]
    point = browser.viewport().rect().center()
    wheel = QWheelEvent(QPointF(point), QPointF(browser.viewport().mapToGlobal(point)),
                        QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    app.sendEvent(browser.viewport(), wheel)
    assert bar.value() > 0
    bar.setValue(reader._slots[1].y() + 20)
    app.processEvents()
    assert bar.value() > 0 and 1 in reader._browsers
    assert reader.seek_index is None
    reading_position = bar.value()
    player._position = 1
    player._render_position()
    assert reader.seek_index is None and bar.value() == reading_position

    # The end is a resumed WAV after a long gap, while the first clip is Opus.
    seek_click(player.seek, 1)
    app.processEvents()
    assert reader.seek_index == count - 1
    assert player.seek.value() == player.seek.maximum()
    assert player._job is None
    browser, block = verify_visible(reader, count - 1)
    assert "1199" in block.text()
    assert block.text().startswith("▶ ")
    assert browser._seek_block == block.blockNumber()
    assert len(reader._browsers) <= 4

    QTest.keyClick(player.seek, Qt.Key_Left)
    app.processEvents()
    assert player.seek.value() == player.seek.maximum() - 5000
    assert reader.seek_index == count - 1  # nearest chunk across this gap
    assert player._job is None

    # Selecting and copying text must remain independent of the seek highlight.
    cursor = QTextCursor(block)
    cursor.setPosition(block.position() + block.text().index("Transcript"))
    left = browser.cursorRect(cursor).center()
    cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.MoveAnchor, len("Transcript entry 1199"))
    right = browser.cursorRect(cursor).center()
    QTest.mousePress(browser.viewport(), Qt.LeftButton, pos=left)
    QTest.mouseMove(browser.viewport(), right)
    QTest.mouseRelease(browser.viewport(), Qt.LeftButton, pos=right)
    browser.copy()
    assert "Transcript entry 1199" in app.clipboard().text()
    assert browser._seek_block == block.blockNumber()

    seek_click(player.seek, 0)
    app.processEvents()
    assert reader.seek_index == 0
    verify_visible(reader, 0)
    assert player.seek.value() == 0
    if docked:
        host._set_active_pane("right")
        host._open_find_bar()
        host._find_bar.set_query_text("entry 0989")
        host._on_find_query_changed("entry 0989")
        assert reader.find_index == 989
        verify_visible(reader, 989)
        host._transcription_filter = "system"
        host._update_transcription_filter()
        assert len(host._find_right_texts()) == 600
    else:
        overview.back()
        overview.open_source("Transcript")
        assert overview.playback is player and player.seek.isEnabled()

    other = overview.db.create_session("Other session", START, status="completed")
    if docked:
        host._select_session_by_id(other)
    else:
        host._open_session_overview(other)
        host.session_overview.open_source("Transcript")
        reader = host.session_overview.detail.findChild(SavedTranscript)
    assert reader.seek_index is None


def test_dock_timestamp_link_plays_and_respects_capture(host, app, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    fixture_transcript(overview, path, 2)
    started = []
    monkeypatch.setattr(playback, "play_timeline",
                        lambda _timeline, job, speed: started.append(job.position))
    player, reader, _ = view_transcript(host, overview, docked=True)
    wait_for(lambda: player.seek.isEnabled() and reader._browsers)
    browser = reader._browsers[0]
    target = browser.document().findBlockByNumber(1)
    cursor = QTextCursor(target)
    cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.MoveAnchor, 3)
    marker = browser.cursorRect(cursor).center()
    assert browser.anchorAt(marker).startswith("playback:")
    QTest.mouseClick(browser.viewport(), Qt.LeftButton, pos=marker)
    wait_for(lambda: started == [35])
    wait_for(lambda: player._job is None)

    manager = host.session_manager
    manager.start_session("New capture")
    QTest.mouseClick(browser.viewport(), Qt.LeftButton, pos=marker)
    assert started == [35]
    assert not player.seek.isEnabled()
    assert "Stop the current recording" in player.status.text()


@pytest.fixture
def themed_host(request, app, appearance):
    previous_theme, previous_palette = theme._selection, app.palette()
    previous_stylesheet = app.styleSheet()
    theme.activate(appearance)
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    try:
        yield request.getfixturevalue("host")
    finally:
        theme.activate(previous_theme)
        app.setPalette(previous_palette)
        app.setStyleSheet(previous_stylesheet)


@pytest.mark.parametrize("appearance", ["light", "dark"])
def test_native_transcript_renders(request, app, monkeypatch, tmp_path, appearance):
    # The global stylesheet repolishes every widget in QApplication, including
    # windows left by earlier tests. Exercise it in a fresh Qt process.
    if os.environ.get("CHRONICLE_BU258_RENDER_CHILD") != "1":
        env = dict(os.environ, CHRONICLE_BU258_RENDER_CHILD="1", QT_QPA_PLATFORM="offscreen")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "--basetemp", str(tmp_path / "render"), request.node.nodeid],
            env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return

    host = request.getfixturevalue("themed_host")
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    fixture_transcript(overview, path, 38)
    for docked in (False, True):
        host.resize(970 if docked else 780, 730)
        player, reader, pane = view_transcript(host, overview, docked)
        wait_for(lambda: player.seek.isEnabled() and reader._browsers)
        seek_click(player.seek, 1)
        app.processEvents()
        browser, block = verify_visible(reader, 37)
        assert browser.document().defaultFont().pixelSize() == 16
        assert browser._seek_block == block.blockNumber() and "0037" in block.text()
        assert browser.width() <= reader.viewport().width()
        destination = os.environ.get("BU258_RENDER_DIR")
        if destination:
            name = "dock" if docked else "expanded"
            region = QRect(pane.mapTo(host, QPoint()), pane.size())
            assert host.grab(region).save(str(Path(destination) / f"{appearance}-{name}.png"))
