"""BU241 semantic modes, companion runtime and restart contract."""
import json
import os
from pathlib import Path
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from src.app import theme
from src.app.ui_kit import desktop_qss
from test_bu223 import app, db, manager, bridge, window, fixed_name


@pytest.mark.parametrize("stored,expected", [("classic", "light"), ("synthwave", "dark"),
    ("boring_corporate", "dark"), ("light", "light"), ("dark", "dark"),
    ("system", "system"), ("unknown", "system"), (None, "system")])
def test_legacy_mapping_is_read_only(stored, expected):
    prefs = {"ui_theme": stored, "sessions": [1], "other": "kept"}
    original = json.dumps(prefs)
    assert theme.read_preference(prefs) == expected
    assert json.dumps(prefs) == original


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_runtime_palette_and_native_sheet(mode, app, monkeypatch):
    previous, selection = theme._active, theme._selection
    try:
        monkeypatch.setattr(theme, "_active", mode)
        assert theme.semantic("canvas") == theme.SEMANTIC[mode]["canvas"]
        assert theme.app_palette().color(QPalette.Text).name().upper() == theme.semantic("text")
        assert theme.remap(desktop_qss()) == desktop_qss()
        assert not theme.is_pixel()
    finally:
        theme._active, theme._selection = previous, selection


def test_canonical_tokens_are_packaged():
    assert theme.SEMANTIC == json.loads(Path("docs/design/uiux/theme/tokens.json").read_text())


@pytest.mark.parametrize("stored,system,expected", [("classic", "dark", "light"),
    ("boring_corporate", "light", "dark"), ("system", "dark", "dark"),
    ("system", "light", "light")])
def test_restart_resolves_mode_without_changing_preferences(tmp_path, stored, system, expected):
    path = tmp_path / "preferences.json"
    path.write_text(json.dumps({"ui_theme": stored, "notes": "keep me"}))
    before = path.read_bytes()
    code = '''import json, sys
from src.app import theme
prefs=json.load(open(sys.argv[1]))
theme.system_mode=lambda: sys.argv[2]
print(theme.activate(theme.read_preference(prefs)), theme.selected())
'''
    result = subprocess.run([sys.executable, "-c", code, str(path), system],
                            text=True, capture_output=True, timeout=10, check=True)
    assert result.stdout.strip() == f"{expected} {theme.normalize(stored)}"
    assert path.read_bytes() == before


def test_switcher_keyboard_stop_and_draft(window, bridge, app):
    window.show()
    window.activateWindow()
    app.processEvents()
    window.start_button.click()
    assert window.switcher.width() == 110
    assert window.current_view_name() == "notes"
    notes = window._buttons["notes"]
    notes.setFocus()
    QTest.keyClick(notes, Qt.Key_Right)
    assert window.current_view_name() == "transcript"
    assert window._buttons["transcript"].isChecked()
    assert window._buttons["transcript"].hasFocus()
    window.ask_input.setText("Unsent draft")
    window.show_view("notes")
    assert window.ask_input.text() == "Unsent draft"
    window.start_button.click()
    assert window.session_status.text() == "Session ended"
    assert window.ask_input.text() == "Unsent draft"
    assert window.ask_input.isEnabled()
    assert window.home_button.accessibleName()


def test_general_has_only_three_modes():
    from src.app.settings_dialog import SettingsDialog
    assert "Appearance" not in SettingsDialog.PAGES
    assert list(theme.THEMES) == ["light", "dark", "system"]


def test_render_companion_states(window, app, tmp_path):
    """Actual widget renders, including existing ChatEntry loading/error states."""
    mode = os.environ.get("BU241_RENDER_MODE", "light")
    window.show()
    window.resize(window.MIN_SIZE if os.getenv("BU241_RENDER_MINIMUM") else QSize(420, 760))
    app.processEvents()
    target = Path(os.environ.get("BU241_RENDER_DIR", str(tmp_path)))
    target.mkdir(parents=True, exist_ok=True)
    def save(state):
        app.processEvents()
        assert window.ask_bar.rect().contains(window.add_document_button.geometry())
        assert window.ask_bar.rect().contains(window.ask_input.geometry())
        assert window.grab().save(str(target / f"{mode}-{state}.png"))
    save("idle")
    window.start_button.click()
    window.title.set_text("Algorithms · Lecture 12", editable=True)
    QTest.qWait(100)
    notes = window.view("notes")._notepad
    notes.editor.setPlainText("Stable sorting\n\nEqual keys keep their original order.\n\nReview merge sort before the next lecture.")
    from types import SimpleNamespace
    window.view("transcript")._add_record(SimpleNamespace(source="system", speaker="1",
        text="A stable sort preserves the relative order of equal keys.",
        display_text="A stable sort preserves the relative order of equal keys.",
        timestamp=0, time_label="03:14", start_dt=None, end_dt=None), 0)
    for name in ("notes", "transcript", "chat"):
        window.show_view(name)
        if name == "chat":
            save("empty-chat")
            completed = window.view("chat").post_auto_answer("Why use a stable sort?", "02:48")
            completed.append("It keeps equal keys in their original order.\nFrom transcripts: [02:48] Lecture explanation.")
            completed.finish(None)
        save(name)
    chat = window.view("chat")
    entry = chat.post_auto_answer("What is a stable sort?", "03:14")
    save("loading")
    entry.fail("Local AI connection unavailable. Check Settings and try again.")
    save("error")
    window.start_button.click()
    app.processEvents()
    assert window.title.label.text() == "Algorithms · Lecture 12"
    assert window.body.currentWidget() is chat
    assert window.content_heading.text() == "Chat"
    save("stopped")


def test_reduced_motion_keeps_navigation_without_flash(window):
    window.start_button.click()
    entry = window.view("chat").post_auto_answer("Question", "00:01")
    theme.set_reduced_motion(True)
    try:
        window.view("chat").scroll_to_entry(entry)
        assert not entry.property("flash")
    finally:
        theme.set_reduced_motion(False)


@pytest.mark.parametrize("scheme,expected", [(Qt.ColorScheme.Dark, "dark"), (Qt.ColorScheme.Light, "light")])
def test_system_uses_qt_appearance(app, monkeypatch, scheme, expected):
    from types import SimpleNamespace
    from PySide6.QtGui import QGuiApplication
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: SimpleNamespace(colorScheme=lambda: scheme))
    assert theme.system_mode() == expected


def test_keyboard_rename_and_text_scale(window, app):
    window.show()
    window.activateWindow()
    app.processEvents()
    window.start_button.click()
    QTest.keyClick(window.title, Qt.Key_F2)
    assert window.title.currentWidget() is window.title.edit
    QTest.keyClick(window.title.edit, Qt.Key_Escape)
    assert window.title.currentWidget() is window.title.label
    QTest.qWait(100)
    notes = window.view("notes")._notepad
    notes.set_font_size(24)
    assert notes.font_size() == 24
    window.resize(340, 480)
    app.processEvents()
    assert window.switcher.width() == 110
    assert window.ask_input.width() > 100


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_native_legacy_greys_are_semantic(mode, monkeypatch):
    monkeypatch.setattr(theme, "_active", mode)
    qss = theme.remap(theme.NATIVE_QSS + "QWidget { background: #000000; color: #ECECEC; }")
    assert theme.semantic("canvas") in qss
    assert theme.semantic("text") in qss


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_shared_session_card_and_speaker_palette_startup(mode):
    code = """from src.app import theme
import sys
theme.activate(sys.argv[1])
from PySide6.QtWidgets import QApplication
app = QApplication([])
from src.app.pixel_widgets import PixelSessionCard
card = PixelSessionCard('Lecture', '10:00', True, True)
theme.set_reduced_motion(True)
card.progress.set_progress(40, 'Finding speakers…')
assert card.progress.value() == 40
assert not card.progress._timer.isActive()
assert theme.speaker_color(1, False) == theme.semantic('secondary')
assert theme.progress_color('text') == theme.semantic('text')
print('ready')
"""
    result = subprocess.run([sys.executable, "-c", code, mode],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ready"


def test_settings_selects_modes_and_restarts_without_overwriting_other_prefs():
    code = '''from src.app import theme
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
app=QApplication([])
from tests.test_bu186 import Harness
from src.app.settings_dialog import SettingsDialog
w=Harness({'ui_theme':'synthwave','unrelated':'keep'})
with patch.object(SettingsDialog, '_start_ai_test'):
    dialog=SettingsDialog(w)
assert dialog.theme_combo.currentData() == 'dark'
for mode in ('light', 'system'):
    dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData(mode))
    assert w._prefs['ui_theme'] == mode
    assert w._prefs['unrelated'] == 'keep'
called=[]
w._restart_app=lambda: called.append(True)
dialog._on_theme_restart()
app.processEvents()
assert called == [True]
print('ready')
'''
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'ready'
