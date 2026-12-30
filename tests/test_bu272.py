"""BU272 - window.py split, part 1: moved names import from old and new paths."""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from src.app import window  # noqa: E402  (loads the mixins in the right order)

MOVED = {
    "threads": ["AssistantQueryThread", "RagBackfillThread"],
    "records": ["TranscriptRecord"],
    "speaker_settings": ["SpeakerSettingsDialog"],
    "recording": ["_CloudLiveEngine", "_RecordingTranscriptionWorkers", "_RecordingSessionManager"],
    "sidebar": ["SessionDragFilter", "FolderSidebar", "SessionSuggestionDelegate",
                "SESSION_MIME", "folder_label", "fill_folder_sidebar"],
    "preferences_mixin": ["PreferencesMixin"],
    "transcript_mixin": ["TranscriptMixin"],
    "search_mixin": ["SearchMixin"],
    "summary_mixin": ["SummaryMixin"],
    "notes_mixin": ["NotesMixin"],
    "folders_mixin": ["FoldersMixin"],
    "mute_mixin": ["MuteMixin"],
}


@pytest.mark.parametrize("module,names", MOVED.items())
def test_moved_names_import_from_both_paths(module, names):
    import importlib
    new = importlib.import_module(f"src.app.main_window.{module}")
    for name in names:
        assert getattr(window, name) is getattr(new, name)


def test_main_window_uses_every_mixin():
    for module, names in MOVED.items():
        if module.endswith("_mixin"):
            assert issubclass(window.MainWindow, getattr(window, names[0]))
    assert hasattr(window.MainWindow, "_get_preference")
    assert hasattr(window.MainWindow, "_open_find_bar")


def test_window_py_is_under_6000_lines():
    path = Path(window.__file__)
    assert len(path.read_text(encoding="utf-8").splitlines()) < 6000
