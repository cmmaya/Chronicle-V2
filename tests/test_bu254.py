"""Editorial navigation regression and opt-in real-widget evidence."""
import os
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, qVersion
from PySide6.QtGui import QFontInfo
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from src.app import theme
if os.getenv("BU254_CAPTURE"):
    theme.activate(os.getenv("BU254_MODE", "light"))
from test_bu224 import app, host


@pytest.fixture
def completed_overview(host, app, monkeypatch):
    mode = os.getenv('BU254_MODE', 'light')
    previous = theme.active()
    theme.activate(mode)
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    def submit(_name, work, done):
        try:
            result = work()
        except Exception as error:
            done(None, error)
        else:
            done(result, None)

    monkeypatch.setattr(host.session_manager, "submit_job", submit, raising=False)
    db = host.session_manager.db
    stamp = datetime(2026, 12, 3, 11, 6)
    sid = db.create_session('Search design review', stamp)
    folder = db.create_folder('Design reviews')
    db.update_session(sid, folder_id=folder, description='Review the proposed search experience.',
                      status='completed', end_time=stamp.timestamp() + 3300)
    db.add_summary(sid, 'overview', (
        'The team reviewed the proposed search experience, including how results '
        'are ranked, how to surface related documents, and how to make results '
        'readable at a glance. The next review will focus on testing the design '
        'with a representative set of queries and a larger local library.'
    ), 'fixture')
    db.save_session_notes(sid, [
        {'block_id': str(i), 'text': text, 'timestamp': int(stamp.timestamp())}
        for i, text in enumerate([
            '- Review how the ranking handles short queries.',
            '- Compare result labels in both appearances.',
            '- Confirm that search works fully offline.',
        ])
    ])
    db.add_transcript(sid, stamp, (
        'Today we will walk through search ranking and the results layout. '
        'After we review the first set of queries, we can decide how much '
        'source context readers need before opening a result.'
    ), 'microphone')
    db.add_session_document(sid, 'search-review.md', 'md', 128, 'Search design review.')
    cid = db.create_conversation(sid, 'Follow-up on search ranking')
    db.add_message(cid, 'user', 'Which ranking cases should we test?')
    db.add_message(cid, 'assistant', 'Try short and ambiguous queries.')
    db.connection.execute('UPDATE assistant_conversations SET created_at = ?, updated_at = ? WHERE id = ?',
                          (int(stamp.timestamp()), int(stamp.timestamp()), cid))
    db.connection.commit()
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1585, 992)
    host._show_workspace('sessions')
    host.sessions_explorer.open_session(sid)
    app.processEvents()
    yield host.session_overview
    theme.activate(previous)


def test_expand_buttons_keep_keyboard_target_and_session_selection(completed_overview, host, app):
    overview = completed_overview
    assert host.sessions_workspace_button.isChecked()
    assert not host.chat_workspace_button.isChecked()
    overview.composer.setPlainText('Unsent question')
    for name, button in overview.openers.items():
        assert button.accessibleName() == f'Expand {name.lower()}'
        assert button.iconSize().width() == 14
        assert min(button.width(), button.height()) >= 32
        button.setFocus()
        QTest.keyClick(button, Qt.Key_Space)
        assert overview.pages.currentWidget() is not overview.overview
        overview.back()
        app.processEvents()
        assert overview.composer.toPlainText() == 'Unsent question'
        assert button.hasFocus()


def test_narrow_split_keeps_question_and_notes_controls_usable(completed_overview, host, app):
    host.resize(900, 780)
    host._show_workspace('chat')
    host.dock_workspace.apply(['Chat', 'Notes'])
    app.processEvents()
    assert host.center_shell.width() <= host.dock_workspace.panes[0].width()
    for control in (host.question_input, host.agent_combo, host.send_button):
        assert host.chat_input_bar.rect().contains(control.geometry())
    notes = host._workspace_notes
    for button in (notes.screenshot_button, notes.enhance_button):
        assert button.width() >= button.sizeHint().width()
    host.question_input.setFocus()
    QTest.keyClicks(host.question_input, 'A question in split view')
    assert host.question_input.toPlainText() == 'A question in split view'


@pytest.mark.skipif(not os.getenv('BU254_CAPTURE'), reason='set BU254_CAPTURE to an output directory')
def test_capture(completed_overview, host, app):
    overview = completed_overview
    out = Path(os.environ['BU254_CAPTURE'])
    out.mkdir(parents=True, exist_ok=True)
    mode = os.getenv('BU254_MODE', 'light')

    def capture(name, widget=host):
        QTest.qWait(100)
        app.processEvents()
        assert widget.grab().save(str(out / f'{mode}-{name}.png'))

    capture('1585-overview')
    host.resize(1440, 960)
    capture('1440-overview')
    heading = next(widget for widget in overview.findChildren(QLabel)
                   if widget.text() == 'Search design review')
    (out / f'{mode}-environment.txt').write_text(
        f'OS: {os.uname().sysname} {os.uname().machine}\nQt: {qVersion()}\n'
        f'Heading font: {QFontInfo(heading.font()).family()}\n'
        f'Platform: {app.platformName()}\nDPR: {host.devicePixelRatioF()}\n'
        f'Logical DPI: {host.logicalDpiY()}\nText scaling: fixture defaults\n'
        f'Fixture: test_bu254.completed_overview\nFraming: full window widget\n'
    )
    overview.composer.setPlainText('Unsent question')
    for name in overview.openers:
        overview.openers[name].click()
        capture(name.lower())
        overview.back()
    capture('restored')
    overview.history_button.click()
    capture('history-modal', overview.history_dialog)
    overview.history_dialog.reject()
    overview.openers['Summary'].setFocus()
    capture('focus')
    button = overview.openers['Summary']
    QTest.mouseMove(button, button.rect().center())
    capture('hover')
    QTest.mousePress(button, Qt.LeftButton, pos=button.rect().center())
    capture('pressed')
    QTest.mouseRelease(button, Qt.LeftButton, pos=button.rect().center())
    if overview.pages.currentWidget() is not overview.overview:
        overview.back()
    overview.send.setDisabled(True)
    capture('disabled')
    overview.send.setEnabled(True)
    prepared = overview.db.create_session('Prepare the next review', datetime(2026, 12, 4, 11))
    overview.db.update_session(prepared, status='prepared')
    host._open_session_overview(prepared)
    capture('prepared')
    overview.db.update_session(prepared, summary_status='processing', transcription_status='processing')
    host.session_overview.refresh()
    capture('processing')
    host._open_session_overview(overview.sid)
    host.resize(900, 780)
    capture('narrow')
    host._show_workspace('sessions')
    capture('sessions')
    explorer = host.sessions_explorer
    explorer.set_layout('cards', persist=False)
    explorer.search.setText('Search')
    capture('sessions-cards')
    overview.db.create_session('Search accessibility review for keyboard navigation and long titles',
                              datetime(2026, 12, 5, 11))
    explorer.reload()
    capture('sessions-long-title')
    host._show_workspace('chat')
    host.dock_workspace.apply(['Chat', 'Notes'])
    capture('chat')
    host.resize(1440, 960)
    host.dock_workspace.apply(['Chat'])
    capture('chat-home')
    host._load_conversation(overview.conversations()[0]['id'])
    capture('chat-started')
    host.dock_workspace.apply(['Chat', 'Notes'])
    capture('chat-split')
    host.dock_workspace.apply(['Transcript'])
    capture('transcript-full')
    host._toggle_start_session_popover()
    capture('start-session', host._start_popover)
    host._start_popover.dismiss()
    host.open_settings()
    capture('settings', host._settings_dialog)
    host._settings_dialog.reject()
