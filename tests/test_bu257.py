"""Saved Transcript navigation, playback and interaction regression tests."""
from datetime import timedelta

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTextBrowser

from src.app.workspace.playback import WaveformSlider
from test_bu250 import START, app, chunk, host, setup_overview, tone, wait_for


def add_history(db, session_id, length):
    for index in range(length):
        db.add_transcript(session_id, START + timedelta(seconds=index * 35),
                          f"Transcript entry {index:04d}", "mic" if index % 2 else "system")


def test_saved_pages_bound_widgets_and_find_beyond_first_page(app, host, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    add_history(overview.db, overview.sid, 1200)
    host._show_workspace("chat")
    host._select_session_by_id(overview.sid)
    assert host.dock_workspace.apply(["Chat", "Transcript"])
    wait_for(host._dock_playback.seek.isEnabled)

    assert len(host._transcription_history) == 1200
    assert host._transcription_layout.count() <= host._TRANSCRIPT_PAGE_SIZE + 1
    assert host._transcript_page == 0
    host._transcript_next.click()
    assert host._transcript_page == 1
    assert max(host._dock_playback.seek.peaks) > 0

    host._set_active_pane("right")
    host._open_find_bar()
    host._find_bar.set_query_text("entry 1199")
    host._on_find_query_changed("entry 1199")
    assert host._find_highlighted_row.property("find_text").endswith("1199")
    assert host._transcript_page > 1
    assert host._transcription_layout.count() <= host._TRANSCRIPT_PAGE_SIZE + 1
    host._transcription_filter = "system"
    host._update_transcription_filter()
    assert len(host._find_right_texts()) == 600


def test_switched_session_discards_queued_and_late_transcripts(app, host, monkeypatch, tmp_path):
    overview, _ = setup_overview(host, app, monkeypatch, tmp_path)
    db = overview.db
    other = db.create_session("Other session", START, status="completed")
    add_history(db, overview.sid, 17)
    db.add_transcript(other, START, "Other transcript", "mic")
    pending = []
    monkeypatch.setattr(host.session_manager, "submit_job", lambda *args: None, raising=False)
    monkeypatch.setattr(host, "_run_document_job", lambda fn, done: pending.append((fn, done)))

    host._show_workspace("chat")
    host._select_session_by_id(overview.sid)
    first_token = host._transcript_request
    first_read, first_done = pending.pop()
    first_result = first_read()
    host._select_session_by_id(other)
    second_read, second_done = pending.pop()
    assert first_token.is_set() and first_read() is None
    assert host._transcript_message.text() == "Loading transcript…"
    second_done(second_read(), None)
    first_done(first_result, None)
    assert len(host._transcription_history) == 1
    assert host._transcription_history[0].endswith("Other transcript")
    assert host._transcript_request is None
    assert not host._transcript_message.isVisible()


def test_expanded_pages_reopen_with_one_ready_player(app, host, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    add_history(overview.db, overview.sid, 125)
    overview.open_source("Transcript")
    player = overview.playback
    wait_for(player.seek.isEnabled)
    browser = overview.detail.findChild(QTextBrowser)
    assert "entry 0000" in browser.toPlainText()
    assert "entry 0124" not in browser.toPlainText()
    later = next(x for x in overview.detail.findChildren(QPushButton) if x.text() == "Later")
    later.click()
    later.click()
    assert "entry 0124" in browser.toPlainText()
    overview.back()
    overview.open_source("Transcript")
    assert overview.playback is player
    assert player.isVisible() and player.seek.isEnabled() and player.seek.peaks
    assert not player._poll.isActive()
    assert "entry 0000" in overview.detail.findChild(QTextBrowser).toPlainText()


def test_drag_gestures_clear_only_owned_state(app, host, monkeypatch, tmp_path):
    overview, path = setup_overview(host, app, monkeypatch, tmp_path)
    chunk(path, "mic", 0, tone(440))
    host._show_workspace("chat")
    host._select_session_by_id(overview.sid)
    dock = host.dock_workspace
    assert dock.apply(["Transcript"])
    player = host._dock_playback
    wait_for(player.seek.isEnabled)
    slider = player.findChild(WaveformSlider)
    point = QPoint(slider.width() * 3 // 4, slider.height() // 2)
    QTest.mousePress(slider, Qt.LeftButton, pos=point)
    assert slider.isSliderDown() and slider.value() == 0
    QTest.keyClick(slider, Qt.Key_Escape)
    QTest.mouseRelease(slider, Qt.LeftButton, pos=point)
    assert not slider.isSliderDown() and slider.value() == 0

    tabs = dock.tabs[0]
    chat = tabs.tabRect(0).center()
    QTest.mousePress(tabs, Qt.LeftButton, pos=chat)
    assert tabs.origin is not None
    QApplication.sendEvent(tabs, QEvent(QEvent.UngrabMouse))
    assert tabs.origin is None and tabs.before_drag is None
    QTest.mouseRelease(tabs, Qt.LeftButton, pos=chat)

    QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
    try:
        assert dock.apply(["Chat", "Transcript"])
        assert player.isVisible() and not slider.isSliderDown()
        assert QApplication.overrideCursor().shape() == Qt.WaitCursor
        assert tabs.cursor().shape() != Qt.IBeamCursor
        assert dock.splitter.handle(1).cursor().shape() == Qt.SplitHCursor
    finally:
        QApplication.restoreOverrideCursor()
