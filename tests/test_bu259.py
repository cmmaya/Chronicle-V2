"""Content-sized chat messages, responsive wrapping and real sent times."""
from datetime import datetime

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from src.app import theme
from src.app.pixel_widgets import bubble_of_row
from test_bu224 import app as base_app, host
from tests.theme_harness import ran_in_fresh_qt


@pytest.fixture
def app(base_app, request):
    previous = theme.active()
    theme.activate(getattr(request.node, 'callspec', None).params.get('mode', 'light')
                   if hasattr(request.node, 'callspec') else 'light')
    base_app.setPalette(theme.app_palette())
    base_app.setStyleSheet(theme.app_wide_qss())
    yield base_app
    theme.activate(previous)
    base_app.setPalette(theme.app_palette())
    base_app.setStyleSheet(theme.app_wide_qss())


@pytest.mark.parametrize('mode', ['light', 'dark'])
def test_compact_questions_wrap_and_resize(request, tmp_path, mode):
    if ran_in_fresh_qt(request.node.nodeid, tmp_path / "render"):
        return
    app = request.getfixturevalue("app")
    host = request.getfixturevalue("host")
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1200, 850)
    host._show_workspace('chat')
    short = bubble_of_row(host._add_message_to_conversation('user', '+'))
    long = bubble_of_row(host._add_message_to_conversation('user', 'A long question about this session. ' * 8))
    multiline = bubble_of_row(host._add_message_to_conversation('user', 'First line\nSecond line'))
    QTest.qWait(60)
    assert short.width() < 90
    assert short.width() < multiline.width() < long.width()
    assert short.x() + short.width() == long.x() + long.width()
    assert 'border-radius: 18px' in short.styleSheet()
    assert short.label.selectedText() == ''
    assert short.label.textInteractionFlags() & Qt.TextSelectableByMouse
    for width in [760, 1100]:
        host.resize(width, 850)
        QTest.qWait(60)
        for bubble in [short, long, multiline]:
            assert bubble.width() <= host._answer_scroll_area.viewport().width()
            assert bubble.label.height() >= bubble.label.heightForWidth(bubble.label.width())
    host._add_message_to_conversation('assistant', 'Here is a concise answer with **clear formatting**.\n\nYour messages now fit their content.')
    app.processEvents()
    if __import__('os').getenv('BU259_CAPTURE'):
        host.grab().save(f'/tmp/BU259-{mode}.png')


def test_sent_time_and_reopened_history(request, tmp_path):
    if ran_in_fresh_qt(request.node.nodeid, tmp_path / "render"):
        return
    request.getfixturevalue("app")
    host = request.getfixturevalue("host")
    theme.activate('light')
    db = host.session_manager.db
    stamp = int(datetime(2024, 6, 15, 9, 32, 17).timestamp())
    cid = db.create_conversation(None, 'Timestamp check')
    mid = db.add_message(cid, 'user', 'Remember this question')
    db.connection.execute('UPDATE assistant_messages SET timestamp = ? WHERE id = ?', (stamp, mid))
    db.connection.commit()
    # Exercise the actual saved conversation loader.
    host._load_conversation(cid)
    rows = [host._answer_layout.itemAt(i).widget() for i in range(host._answer_layout.count())]
    row = next(row for row in rows if row and row.property('role') == 'user')
    bubble = bubble_of_row(row)
    assert bubble.toolTip() == 'Sent Jun 15, 2024 at 09:32:17'
    assert bubble.label.toolTip() == bubble.toolTip()
    fresh = bubble_of_row(host._add_message_to_conversation('user', 'New message'))
    assert datetime.now().strftime('%b %d, %Y') in fresh.toolTip()
    unknown = bubble_of_row(host._add_message_to_conversation('user', 'Old import', sent_at=None))
    assert unknown.toolTip() == 'Sent time unavailable'
