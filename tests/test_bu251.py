"""Companion attachment routing reuses the session document workflow."""
from unittest.mock import Mock
import pytest
from PySide6.QtWidgets import QApplication
from src.app.companion import CompanionBridge, CompanionWindow
from src.app import theme

@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_attachment_uses_displayed_session_snapshot():
    callback = Mock()
    bridge = CompanionBridge(open_documents=callback)
    bridge.session_info = Mock(return_value={'id': 7, 'name': 'Lecture'})
    parent = object()
    bridge.add_documents(parent)
    bridge.session_info.return_value = {'id': 8, 'name': 'Next'}
    callback.assert_called_once_with(7, 'Lecture', parent)
    bridge.session_info.return_value = None
    bridge.add_documents(parent)
    assert callback.call_count == 1


def test_shared_plus_is_disabled_without_session(app):
    bridge = CompanionBridge()
    window = CompanionWindow(bridge)
    assert window.add_document_button.text() == '+'
    assert not window.add_document_button.isEnabled()
    assert 'Start a session' in window.add_document_button.toolTip()
    window.close()


@pytest.mark.parametrize('palette', ['light', 'dark'])
def test_auto_answer_has_explicit_checked_contrast(app, palette):
    from src.app.companion.answer_deck import AnswerDeck
    theme.activate(palette)
    deck = AnswerDeck()
    deck.set_auto(True)
    assert deck.auto_switch.text() == 'Auto-answer: on'
    assert theme.semantic('on_action') != theme.semantic('action')
    assert theme.semantic('on_action') in deck.styleSheet()
    deck.close()


def test_plus_routes_from_each_view(app):
    bridge = CompanionBridge(open_documents=Mock())
    window = CompanionWindow(bridge)
    bridge.session_info = Mock(return_value={'id': 42, 'name': 'Class'})
    # Recording-state refresh controls the shared composer in every view.
    window._set_live_controls(False, has_session=True)
    for view in ('notes', 'transcript', 'chat'):
        window.show_view(view)
        window.add_document_button.click()
        bridge._open_documents.assert_called_with(42, 'Class', window)
    assert bridge._open_documents.call_count == 3
    window.close()


def test_launch_resets_single_window():
    from src.app.window import MainWindow
    host = Mock()
    MainWindow._show_startup_window(host)
    host.dock_workspace.apply.assert_called_once_with(['Chat'])
    assert host.dock_workspace.suspended is None
    host._raise_main_window.assert_called_once()
    host._open_companion.assert_not_called()
