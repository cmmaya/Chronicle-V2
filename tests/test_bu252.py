"""Owner-requested workspace invariants and native Settings geometry."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QWidget, QToolButton
from src.app import theme
from src.app.workspace.docking import DockWorkspace
from src.app.workspace.modal import WorkspaceModal


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    theme.activate('light')
    return app


def test_chat_retained_and_reading_tabs_move(app):
    dock = DockWorkspace(QWidget(), QWidget())
    dock.add_notes(QWidget())
    dock.set_session(1)
    assert dock.views == ['Chat', 'Notes']
    assert not any('Layout' in button.text() for button in dock.findChildren(QToolButton))
    for side in ('left', 'right'):
        assert dock.arrange('Transcript', side)
        chat_index = dock.views.index('Chat')
        reading_index = 1 - chat_index
        assert dock.tabs[chat_index].isTabVisible(0)
        assert not dock.tabs[chat_index].isTabVisible(1)
        assert not dock.tabs[reading_index].isTabVisible(0)
        dock.select(reading_index, 'Notes')
        assert 'Chat' in dock.views and 'Notes' in dock.views
    dock.restore((['Notes', 'Transcript'], [500, 500], None))
    assert 'Chat' in dock.views
    dock.set_session(None)
    assert dock.views == ['Chat']
    dock.set_session(1)
    assert 'Chat' in dock.views and len(dock.views) == 2
    assert dock.target_at(QPoint(0, 0)) == ('full', True)
    dock.close()


def test_resizable_modal_fits_screen_and_keeps_user_geometry(app):
    owner = QWidget()
    owner.show()
    dialog = WorkspaceModal(owner, (4000, 4000), resizable=True)
    dialog.show()
    app.processEvents()
    assert dialog.windowFlags() & Qt.WindowMaximizeButtonHint
    assert dialog.screen().availableGeometry().contains(dialog.geometry())
    dialog.resize(600, 450)
    owner.resize(900, 700)
    app.processEvents()
    assert dialog.width() == 600
    assert dialog.surface.width() == dialog.width()
    dialog.done(0)
    owner.close()


def test_top_drop_restores_each_single_view_and_tabs(app):
    dock = DockWorkspace(QWidget(), QWidget())
    dock.add_notes(QWidget())
    dock.set_session(1)
    dock.resize(1000, 600)
    for view in ('Chat', 'Notes', 'Transcript'):
        dock.arrange('Notes', 'right')
        assert dock.arrange(view, *dock.target_at(QPoint(500, 10)))
        assert dock.views == [view]
        assert dock.panes[1].isHidden()
        assert all(dock.tabs[0].isTabVisible(i) for i in range(3))
    dock.select(0, 'Chat')
    assert dock.views == ['Chat']
    assert dock.arrange('Notes', *dock.target_at(QPoint(900, 100)))
    assert dock.views == ['Chat', 'Notes']
    assert dock.arrange('Chat', 'right')
    assert dock.views == ['Notes', 'Chat']
    dock.set_session(None)
    assert dock.views == ['Chat']
    assert not dock.arrange('Notes', 'full')
    dock.close()
