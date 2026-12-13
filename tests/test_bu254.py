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
    db.update_session(sid, description='Review the proposed search experience.',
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


@pytest.mark.skipif(not os.getenv('BU254_CAPTURE'), reason='set BU254_CAPTURE to an output directory')
def test_capture(completed_overview, host, app):
    overview = completed_overview
    out = Path(os.environ['BU254_CAPTURE'])
    out.mkdir(parents=True, exist_ok=True)
    mode = os.getenv('BU254_MODE', 'light')

    def capture(name):
        QTest.qWait(100)
        app.processEvents()
        assert host.grab().save(str(out / f'{mode}-{name}.png'))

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
    host.resize(900, 780)
    capture('narrow')
    host._show_workspace('sessions')
    capture('sessions')
    host._show_workspace('chat')
    capture('chat')
