"""Exercise summary generation and persistence with an offline fixture."""

from datetime import datetime


def test_generate_and_store_summary(tmp_path, monkeypatch):
    from src import preferences
    from src.storage.database import Database
    from src.summarization import SummaryGenerator

    monkeypatch.setattr(preferences, "path", lambda: tmp_path / "preferences.json")
    transcript = "We agreed to ship the prototype on Friday."
    summary = "Decision: Ship the prototype on Friday."
    model = "test/summary-model"

    def fake_provider(messages):
        assert transcript in messages[-1]["content"]
        return summary, model

    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    try:
        recorded_at = datetime(2026, 12, 18, 10)
        session_id = db.create_session("Prototype planning", recorded_at)
        db.add_transcript(session_id, recorded_at, transcript, "microphone")
        transcript_text = " ".join(row["text"] for row in db.get_transcripts(session_id))

        generator = SummaryGenerator(db=db, api_key="test-only", custom_instructions="")
        monkeypatch.setattr(generator, "_call_api", fake_provider)
        result = generator.generate_and_store(transcript_text, session_id)

        stored, = db.get_summaries(session_id)
        assert stored["id"] == result["summary_id"]
        assert stored["session_id"] == session_id
        assert stored["summary_type"] == "full"
        assert stored["content"] == result["content"] == summary
        assert stored["model_used"] == result["model_used"] == model
    finally:
        db.disconnect()
