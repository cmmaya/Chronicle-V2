"""BU278 Apple-inspired visual polish: tokens, helpers and offscreen renders.

Renders (before/after) run only when BU278_RENDER is set, one theme per process:

    BU278_RENDER=after BU278_RENDER_MODE=dark QT_QPA_PLATFORM=offscreen \
        python -m pytest tests/test_bu278.py -k render
"""
import os
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from src.app import theme

RENDER = os.environ.get('BU278_RENDER')
MODE = os.environ.get('BU278_RENDER_MODE', 'light')
if RENDER:
    # Widget modules cache colours at import: pick the theme before importing them.
    theme.activate(MODE)

from test_bu224 import app, host  # noqa: E402,F401  (fixtures)


@pytest.mark.skipif(not RENDER, reason='set BU278_RENDER=before|after to render screenshots')
def test_render_surfaces(host, app):
    _render(host, app)


def _render(host, app):
    target = Path('docs/validation/bu278-renders') / RENDER
    target.mkdir(parents=True, exist_ok=True)
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())

    def save(widget, name):
        QTest.qWait(150)
        assert widget.grab().save(str(target / f'{MODE}-{name}.png'))

    db = host.session_manager.db
    sid = db.create_session('Algorithms · Lecture 12', datetime.now())
    db.add_transcript(sid, datetime.now(), 'A stable sort preserves the original order of equal keys.',
                      'microphone')
    host._switch_scope_to_specific(sid)
    conv = db.create_conversation(sid, 'Stable sorting')
    db.add_message(conv, 'user', 'Why use a stable sort?')
    db.add_message(conv, 'assistant',
                   'Equal keys keep their original order. This makes repeated sorting predictable.')
    host._load_conversation(conv)
    host.question_input.setPlainText('Compare this with merge sort')
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 900)
    host.show()
    save(host, 'main-chat')
    host.dock_workspace.arrange('Transcript', 'right')
    save(host, 'main-split')

    host._open_session_overview(sid)
    save(host, 'session-overview')
    host._show_workspace('chat')

    from src.app.meeting_detector import MeetingPrompt
    prompt = MeetingPrompt()
    prompt.ask_start('zoom', 'Weekly sync')
    prompt.show()
    save(prompt, 'meeting-prompt')
    prompt.close()

    companion = host._open_companion()
    companion.resize(420, 720)
    save(companion, 'companion')
    companion.show_view('chat')
    save(companion, 'companion-chat')
    companion.hide()

    host.open_settings()
    dialog = host._settings_dialog
    if dialog is not None:
        dialog.resize(960, 680)
        save(dialog, 'settings')
        dialog.select_page('AI')
        save(dialog, 'settings-ai')
        dialog.close()


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------
import ast  # noqa: E402
import json  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LAYOUT_CALLS = {'setContentsMargins', 'setSpacing', 'addSpacing', 'insertSpacing',
                'setHorizontalSpacing', 'setVerticalSpacing'}
# Surfaces BU278 polished; every literal layout measurement in them is on the
# SPACE scale (or wrapped in theme.px(name, legacy) for the pixel themes).
TOUCHED = sorted(
    [*ROOT.glob('src/app/companion/*.py'), *ROOT.glob('src/app/workspace/*.py'),
     *ROOT.glob('src/app/main_window/*_mixin.py'), *ROOT.glob('src/app/settings/*.py'),
     *ROOT.glob('src/app/ui_kit/*.py')]
    + [ROOT / 'src/app' / name for name in (
        'meeting_detector.py', 'start_session_popover.py', 'settings_dialog.py',
        'documents_dialog.py', 'calendar_dialog.py', 'templates_dialog.py', 'screenshot_viewer.py')])


def _off_scale_literals(path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    bad = []

    def visit(node, inside_px=False):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, 'id', '')
            if name == 'px':
                return  # theme.px('md', 12): 12 is the pixel themes' legacy value
            if name in LAYOUT_CALLS:
                args = node.args[1:] if name == 'insertSpacing' else node.args
                for arg in args:
                    if (isinstance(arg, ast.Constant) and isinstance(arg.value, int)
                            and arg.value not in theme.SPACE_SCALE):
                        bad.append(f'{path.relative_to(ROOT)}:{arg.lineno} {name}({arg.value})')
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return bad


def test_touched_files_use_the_space_scale():
    assert len(TOUCHED) > 30
    bad = [hit for path in TOUCHED for hit in _off_scale_literals(path)]
    assert bad == [], 'Off-scale layout values (use theme.SPACE / theme.px):\n' + '\n'.join(bad)


def test_px_keeps_pixel_layouts_and_uses_scale_elsewhere(monkeypatch):
    monkeypatch.setattr(theme, '_active', theme.LIGHT)
    assert theme.px('md', 12) == 16 and theme.px('sm') == 8
    monkeypatch.setattr(theme, '_active', theme.CLASSIC)
    assert theme.px('md', 12) == 12 and theme.px('sm') == 8


def _luminance(colour):
    channels = [int(colour.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


TEXT_PAIRS = [(fg, bg) for fg in ('text', 'secondary', 'muted', 'disabled_text', 'error', 'success')
              for bg in ('canvas', 'surface', 'navigation', 'workspace_sidebar', 'hover')]
TEXT_PAIRS += [('text', 'pressed'), ('on_action', 'action'),
               ('workspace_on_primary', 'workspace_primary'), ('workspace_accent', 'canvas')]
TEXT_PAIRS += [('text', role) for role in ('blue', 'olive', 'beige', 'workspace_chat_strip',
                                           'workspace_notes_strip', 'overview_summary', 'overview_notes',
                                           'overview_transcript', 'overview_documents',
                                           'overview_details', 'overview_history')]


@pytest.mark.parametrize('mode', ['light', 'dark'])
def test_text_token_pairs_pass_contrast(mode):
    tokens = json.loads((ROOT / 'assets/themes/semantic-tokens.json').read_text())[mode]
    failures = [f'{fg} on {bg}: {contrast(tokens[fg], tokens[bg]):.2f}'
                for fg, bg in TEXT_PAIRS if contrast(tokens[fg], tokens[bg]) < 4.5]
    assert failures == []


@pytest.mark.parametrize('mode,canvas,surface,text', [
    ('light', '#FFFFFF', '#F5F5F7', '#1D1D1F'), ('dark', '#000000', '#1D1D1F', '#F5F5F7')])
def test_apple_neutrals_and_teal_accent_kept(mode, canvas, surface, text):
    tokens = theme.SEMANTIC[mode]
    assert (tokens['canvas'], tokens['surface'], tokens['text']) == (canvas, surface, text)
    # Kickoff decision: Chronicle keeps its teal accent.
    assert tokens['workspace_primary'] == {'light': '#0D4C4E', 'dark': '#A0D8D3'}[mode]
    # The design mirror stays identical (tests/test_bu241.py).
    assert json.loads((ROOT / 'docs/design/uiux/theme/tokens.json').read_text()) == theme.SEMANTIC


def test_design_tokens():
    assert theme.SPACE_SCALE == {0, 4, 8, 16, 24, 48}
    assert 12 <= theme.RADIUS['card'] <= 14 and theme.RADIUS['input'] == 8
    assert all(150 <= ms <= 250 for ms in theme.MOTION_MS.values())
    assert theme.FONT_SIZE['title'] == 22 and theme.FONT_SIZE['section'] == 17
    assert theme.MIN_TARGET['desktop'] >= 32 and theme.READING_MAX_WIDTH == 680


def test_system_font_family(app, monkeypatch):
    from PySide6.QtGui import QFontDatabase
    monkeypatch.setattr(theme, '_active', theme.LIGHT)
    monkeypatch.setattr(QFontDatabase, 'families', staticmethod(lambda: ['Charter', 'Cantarell', 'Inter']))
    assert theme.font_family() == 'Inter'
    monkeypatch.setattr(QFontDatabase, 'families', staticmethod(lambda: ['Segoe UI', 'Inter']))
    assert theme.font_family() == 'Segoe UI'


def test_helpers_follow_tokens(app, monkeypatch):
    from src.app import ui_kit
    monkeypatch.setattr(theme, '_active', theme.LIGHT)
    frame = ui_kit.card()
    assert f"border-radius: {theme.RADIUS['card']}px" in frame.styleSheet()
    margins = frame.layout().contentsMargins()
    assert (margins.left(), margins.top()) == (16, 16) and frame.layout().spacing() == 8
    primary = ui_kit.primary_button('Start')
    assert primary.objectName() == 'PrimaryButton' and primary.minimumHeight() >= 32
    assert 'border-radius: 16px' in primary.styleSheet()
    assert theme.semantic('workspace_primary') in primary.styleSheet()
    ghost = ui_kit.ghost_button('Not now')
    assert 'background: transparent' in ghost.styleSheet() and ':hover' in ghost.styleSheet()
    effect = ui_kit.apply_shadow(frame)
    assert effect.blurRadius() == 24 and (effect.offset().x(), effect.offset().y()) == (0, 4)
    assert effect.color().alpha() == round(255 * 0.06)


def test_every_button_row_and_menu_has_hover_and_focus(monkeypatch):
    from src.app.ui_kit import desktop_qss
    monkeypatch.setattr(theme, '_active', theme.LIGHT)
    qss = desktop_qss()
    for selector in ('QPushButton:hover', 'QPushButton:pressed', 'QPushButton:focus',
                     'QLineEdit:focus', 'QAbstractItemView::item:hover', 'QMenu::item:selected',
                     'QScrollBar::handle:vertical:hover'):
        assert selector in qss


def test_fade_in_animates_and_reduced_motion_skips_it(app, monkeypatch):
    from PySide6.QtWidgets import QWidget
    from src.app.ui_kit import fade_in
    parent = QWidget()
    parent.resize(400, 300)
    child = QWidget(parent)
    child.move(20, 40)
    monkeypatch.setattr(theme, '_reduced_motion', False)
    group = fade_in(child)
    assert group is not None and child.isVisibleTo(parent)
    assert group.animationAt(0).duration() == theme.MOTION_MS['base']
    QTest.qWait(theme.MOTION_MS['base'] + 120)
    assert child.pos().y() == 40 and child.graphicsEffect() is None
    other = QWidget(parent)
    monkeypatch.setattr(theme, '_reduced_motion', True)
    assert fade_in(other) is None
    assert other.isVisibleTo(parent) and other.graphicsEffect() is None
    parent.deleteLater()


def test_meeting_prompt_floats_and_respects_reduced_motion(app, monkeypatch):
    from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget
    from src.app.meeting_detector import MeetingPrompt
    monkeypatch.setattr(theme, '_active', theme.LIGHT)
    parent = QWidget()
    parent.resize(800, 600)
    prompt = MeetingPrompt(parent)
    assert isinstance(prompt.graphicsEffect(), QGraphicsDropShadowEffect)
    monkeypatch.setattr(theme, '_reduced_motion', True)
    prompt.ask_start('zoom', 'Weekly sync')
    assert not prompt.isHidden() and getattr(prompt, '_bu278_fade', None) is None
    expected = parent.height() - prompt.height() - prompt.MARGIN
    assert prompt.y() == expected
    prompt.hide()
    monkeypatch.setattr(theme, '_reduced_motion', False)
    prompt.ask_start('zoom')
    assert prompt._bu278_fade is not None
    parent.deleteLater()


def test_start_popover_uses_calm_motion(host, app, monkeypatch):
    from unittest.mock import Mock
    from PySide6.QtCore import QEasingCurve
    from PySide6.QtWidgets import QPushButton
    from src.app.start_session_popover import StartSessionPopover
    monkeypatch.setattr(theme, '_active', theme.LIGHT)
    anchor = QPushButton('Start', host)
    host.show()
    for reduced, duration in ((False, theme.MOTION_MS['base']), (True, 0)):
        monkeypatch.setattr(theme, '_reduced_motion', reduced)
        popover = StartSessionPopover(host, anchor, run_job=Mock(), default_name='Demo')
        popover.open()
        assert popover._anim.duration() == duration
        assert popover._anim.easingCurve().type() == QEasingCurve.OutCubic
        popover._anim.stop()
        popover.deleteLater()
