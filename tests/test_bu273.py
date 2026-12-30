"""BU273 - window.py part 2 and settings_dialog.py split: moved names import from both paths."""
import importlib
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from src.app import settings_dialog, window  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "src" / "app"

SETTINGS_MOVED = {
    "common": ["PixelToggle", "_SettingCard", "_label", "_SLIDER_QSS", "_NAV_QSS", "CREAM"],
    "ai_service": ["AI_SERVICES", "apply_ai_preferences", "check_ai_connection", "ai_is_offline"],
    "power": ["on_battery"],
    "transcription": ["TRANSCRIPTION_SERVICES", "_TranscriptionCard", "_ProcessingModeCard",
                      "_BackgroundWorkCard", "interface_text"],
    "appearance": ["_ThemePreview", "_ThemeOption", "AppearancePageMixin"],
    "draft": ["PreferencesDraft"],
    "answer_modes": ["_AnswerModesCard"],
    "storage": ["UsageThread", "StoragePageMixin"],
    "ai_page": ["AiPageMixin"],
    "calendar": ["GoogleCallThread", "CalendarPageMixin"],
    "general": ["GeneralPageMixin"],
    "audio": ["AudioPageMixin"],
    "integrations": ["IntegrationsPageMixin"],
    "privacy": ["PrivacyPageMixin"],
    "about": ["AboutPageMixin"],
}

WINDOW_MIXINS = {
    "workspace_mixin": "WorkspaceMixin",
    "assistant_mixin": "AssistantMixin",
    "detached_assistant_mixin": "DetachedAssistantMixin",
    "all_sessions_mixin": "AllSessionsMixin",
    "import_export_mixin": "ImportExportMixin",
    "sessions_mixin": "SessionsMixin",
    "capture_mixin": "CaptureMixin",
    "menus_mixin": "MenusMixin",
}


@pytest.mark.parametrize("module,names", SETTINGS_MOVED.items())
def test_settings_names_import_from_both_paths(module, names):
    new = importlib.import_module(f"src.app.settings.{module}")
    for name in names:
        assert getattr(new, name) is not None
        if not name.endswith("Mixin"):
            assert getattr(settings_dialog, name) is getattr(new, name)


def test_settings_dialog_is_composed_of_page_mixins():
    for module, names in SETTINGS_MOVED.items():
        for name in names:
            if name.endswith("Mixin"):
                assert issubclass(settings_dialog.SettingsDialog,
                                  getattr(importlib.import_module(f"src.app.settings.{module}"), name))


@pytest.mark.parametrize("module,name", WINDOW_MIXINS.items())
def test_main_window_is_composed_of_feature_mixins(module, name):
    mixin = getattr(importlib.import_module(f"src.app.main_window.{module}"), name)
    assert issubclass(window.MainWindow, mixin)
    assert getattr(window, name) is mixin


def test_patching_settings_dialog_on_battery_reaches_moved_cards(monkeypatch):
    from src.app.settings import transcription
    monkeypatch.setattr(settings_dialog, "on_battery", lambda: "patched")
    assert transcription.on_battery() == "patched"


def test_files_are_under_their_size_limits():
    assert len((APP / "window.py").read_text(encoding="utf-8").splitlines()) < 2500
    assert len((APP / "settings_dialog.py").read_text(encoding="utf-8").splitlines()) < 1000
