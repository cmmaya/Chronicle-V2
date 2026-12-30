"""BU205 language settings, prompts, and storage without live services."""
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
from PySide6.QtCore import QTranslator
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from src import paths, secrets
from src.app.settings_dialog import interface_text
from src.app.start_session_popover import StartSessionPopover
from src.app.window import _RecordingSessionManager
from src.assistant.service import AssistantAnswerService
from src.storage.database import Database, SCHEMA_VERSION
from src.summarization.generator import SummaryGenerator
from src.transcription.cloud_engines import DeepgramEngine
from tests.test_session_manager_lifecycle import (
    _NoOpDualRecorder, _NoOpScreenshotCapture, _drop_a_live_chunk, _wait_for,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("override, expected_hint", [("es", "es"), ("", None)])
def test_session_hint_reaches_cloud_and_detected_language_is_stored(
        tmp_path, monkeypatch, override, expected_hint):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(secrets, "get_transcription_key", lambda name: "mock-key")
    hints = []

    def post(self, audio, filename, language, prompt, headers):
        hints.append((language, prompt))
        return httpx.Response(200, json={"results": {"channels": [{
            "detected_language": "es-MX", "alternatives": [{"transcript": "¡Hola!"}],
        }]}})

    monkeypatch.setattr(DeepgramEngine, "_post", post)
    prefs = {"transcription_engine": "deepgram", "transcription_language": "fr"}
    manager = _RecordingSessionManager(read_preferences=prefs.copy)
    manager.dual_recorder_factory = _NoOpDualRecorder
    manager.screenshot_capture_factory = _NoOpScreenshotCapture
    try:
        session = manager.start_session("Lecture", transcription_language=override)
        _drop_a_live_chunk(manager, session, "synthetic")
        assert _wait_for(lambda: manager.db.has_transcripts(session.id))
        assert hints == [(expected_hint, None)]
        assert manager.db.get_original_transcripts(session.id)[0]["language"] == "es"
        prefs["transcription_language"] = "de"
        assert manager._session_language(session.session_path) == expected_hint
        assert manager.load_session(session.id, with_capture=False).transcription_processor.engine.language == expected_hint
    finally:
        manager.close()


def test_migrate_v12_and_keep_mixed_text(tmp_path):
    db = Database(str(tmp_path / "session.db"))
    db.connect()
    now = datetime.now()
    sid = db.create_session("Lecture", now)
    db.add_transcript(sid, now, "Existing transcript", "microphone")
    db.connection.execute("ALTER TABLE transcripts DROP COLUMN language")
    db.connection.execute("PRAGMA user_version = 12")
    db.connection.commit()
    db.disconnect()

    db = Database(str(tmp_path / "session.db"))
    db.connect()
    assert db.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    mixed = "The team will discuss this. Esta semana tenemos más tiempo para las preguntas."
    db.add_transcript(sid, now, mixed, "microphone")
    rows = db.get_original_transcripts(sid)
    assert [(row["text"], row["language"]) for row in rows] == [
        ("Existing transcript", "und"), (mixed, "mul"),
    ]
    db.disconnect()


def test_summary_and_assistant_include_language_instruction(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))
    preference_file = paths.preferences_path()
    preference_file.write_text('{"output_language": "es"}')
    generator = SummaryGenerator(api_key="mock-key")
    messages = []

    def complete(prompt):
        messages.extend(prompt)
        return "Resumen", "mock-model"

    monkeypatch.setattr(generator, "_call_api", complete)
    template = SimpleNamespace(
        template_type=SimpleNamespace(value="full"), system_prompt="Summarize.",
        fields=[], format_user_message=lambda transcript, context: transcript,
    )
    generator.generate("The transcript", template)
    assert "Write the summary in Spanish." in messages[0]["content"]

    assistant = AssistantAnswerService(None)
    messages = assistant._build_messages(
        {"system_instruction": "Answer."}, "The transcript", "What happened?", None,
    )
    assert "Write the answer in Spanish." in messages[0]["content"]

    preference_file.write_text("{}")
    desktop_assistant = AssistantAnswerService(None, follow_session_language=True)
    messages = desktop_assistant._build_messages(
        {"system_instruction": "Answer."}, "The transcript", "What happened?", None,
    )
    assert "predominant language of the session transcript" in messages[0]["content"]


def test_qt_spanish_catalog_and_popup_override(app):
    translator = QTranslator()
    assert translator.load(str(paths.asset_path("translations", "chronicle_es.qm")))
    app.installTranslator(translator)
    try:
        parent = QWidget()
        popup = StartSessionPopover(parent, QPushButton(parent), lambda *_: None, language="en")
        assert popup.language_combo.accessibleName() == "Idioma de transcripción"
        assert popup.selected_language() == "en"
        popup.language_combo.setCurrentIndex(0)
        assert popup.language_combo.currentText() == "Detección automática"
        assert popup.selected_language() == ""
        assert interface_text("Write summaries and answers in") == "Idioma de los resúmenes y las respuestas"
    finally:
        app.removeTranslator(translator)
