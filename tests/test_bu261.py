"""Shared editorial UI family without changing role sizes or pixel themes."""
import pytest
from PySide6.QtGui import QFontDatabase, QFontInfo
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QLineEdit
from src.app import theme
from src.app.chat_presentation import chat_font_css
from src.app.ui_kit.editorial import editorial_font
from tests.theme_harness import ran_in_fresh_qt


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    previous = theme.active()
    yield app
    theme.activate(previous)
    app.setStyleSheet(theme.app_wide_qss())


@pytest.mark.parametrize('mode', ['light', 'dark', theme.BORING_CORPORATE])
def test_controls_and_chat_share_family(request, tmp_path, mode):
    if ran_in_fresh_qt(request.node.nodeid, tmp_path / "render"):
        return
    app = request.getfixturevalue("app")
    theme.activate(mode)
    app.setStyleSheet(theme.app_wide_qss())
    expected = theme.font_family()
    assert expected in chat_font_css()
    assert theme.display_font_family() == expected
    for widget in [QLabel('Transcript'), QPushButton('Settings'), QLineEdit('Notes')]:
        widget.ensurePolished()
        assert QFontInfo(widget.font()).family() == QFontInfo(theme.font(12)).family()
        widget.deleteLater()
    heading = QLabel('Sessions')
    editorial_font(heading)
    assert expected in heading.styleSheet()
    # BU278: bold is the system face's real semibold, or medium where it has none.
    assert f'font-weight: {theme.strong_weight()}' in heading.styleSheet()
    assert '18px' in chat_font_css()
    assert 'monospace' in theme.restyle('font-family: monospace;')
    assert expected in theme.restyle("font-family: 'Courier New';")


def test_fallback_and_pixel_preservation(request, tmp_path, monkeypatch):
    if ran_in_fresh_qt(request.node.nodeid, tmp_path / "render"):
        return
    request.getfixturevalue("app")
    theme.activate('light')
    # BU278: the clean themes use the system sans face, with a generic fallback.
    monkeypatch.setattr(QFontDatabase, 'families', staticmethod(lambda: ['Georgia', 'Inter']))
    assert theme.font_family() == 'Inter'
    monkeypatch.setattr(QFontDatabase, 'families', staticmethod(lambda: []))
    assert theme.font_family() == 'sans-serif'
    monkeypatch.setattr(theme, '_active', theme.CLASSIC)
    assert theme.font_family() == theme.STYLE[theme.CLASSIC]['font']
    assert chat_font_css() == ''
    assert theme.restyle("font-family: 'Courier New';") == "font-family: 'Courier New';"
