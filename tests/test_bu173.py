"""Stored audio readers preserve chunk identity across BU172 compaction."""

import json
from datetime import datetime, timedelta

import numpy as np
import pytest
import soundfile as sf

from src.audio.compactor import compact_session
from src.audio.session_audio import SAMPLE_RATE, has_audio, iter_segments, list_segments
from src.storage.database import Database
from src.transcription.processor import TranscriptionProcessor

START = datetime(2026, 12, 6, 10, 0, 0, 125000)


def write_chunk(session, start, *, source="mic", suffix="", overlap=0):
    end = start + timedelta(seconds=1)
    folder = session / "audio" / source
    folder.mkdir(parents=True, exist_ok=True)
    wav = folder / f"{start:%Y%m%d_%H%M%S}_{end:%Y%m%d_%H%M%S}{suffix}.wav"
    samples = 0.2 * np.sin(np.arange(SAMPLE_RATE + overlap) * 0.12)
    sf.write(wav, samples, SAMPLE_RATE)
    wav.with_suffix(".json").write_text(json.dumps({
        "file_path": str(wav), "timestamp_start": start.isoformat(),
        "timestamp_end": end.isoformat(),
    }))
    return wav


def test_timestamps_match_before_and_after_compaction(tmp_path):
    write_chunk(tmp_path, START, overlap=1600)
    write_chunk(tmp_path, START + timedelta(seconds=4))
    original = list(iter_segments(tmp_path, "microphone"))
    assert compact_session(tmp_path).compacted
    compressed = list(iter_segments(tmp_path, "mic"))
    assert [row[:2] for row in original] == [row[:2] for row in compressed]
    for _, _, samples in compressed:
        assert samples.shape == (SAMPLE_RATE,)
        assert samples.dtype == np.float32
        assert np.max(np.abs(samples)) > 0.1


def test_has_audio_after_removal(tmp_path):
    assert not has_audio(tmp_path)
    write_chunk(tmp_path, START, source="system", suffix="_import")
    assert has_audio(tmp_path)
    assert compact_session(tmp_path).compacted
    assert has_audio(tmp_path)
    (tmp_path / "audio/system.opus").unlink()
    assert not has_audio(tmp_path)


def test_resumed_session_reads_new_wav_and_does_not_duplicate_indexed_chunk(tmp_path):
    covered = write_chunk(tmp_path, START)
    assert compact_session(tmp_path).compacted
    write_chunk(tmp_path, START)
    new = write_chunk(tmp_path, START + timedelta(seconds=4))
    segments = list_segments(tmp_path, "mic")
    assert [(segment.key, segment.compacted) for segment in segments] == [
        (f"mic/{covered.name}", True), (f"mic/{new.name}", False),
    ]


def test_bad_index_falls_back_to_wav(tmp_path):
    wav = write_chunk(tmp_path, START)
    (tmp_path / "audio/mic.opus").touch()
    (tmp_path / "audio/mic.index.json").write_text("{")
    assert [segment.path for segment in list_segments(tmp_path, "mic")] == [wav]


def test_batch_transcribes_opus_and_keeps_repeated_phrases(tmp_path):
    class Engine:
        name = "test"
        is_local = True

        def load(self):
            pass

        def transcribe_file(self, *args, **kwargs):
            raise AssertionError("The indexed chunks no longer have WAV files")

        def transcribe(self, samples, rate, **kwargs):
            assert rate == SAMPLE_RATE
            assert samples.shape == (SAMPLE_RATE,)
            return "repeat these words"

    session = tmp_path / "session"
    write_chunk(session, START)
    write_chunk(session, START + timedelta(seconds=1), suffix="_import")
    assert compact_session(session).compacted
    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    session_id = db.create_session("Audio", START, status="stopped")
    processor = TranscriptionProcessor(str(session), db=db, engine=Engine())
    progress = []
    processor.process_all(session_id, progress=lambda done, total: progress.append((done, total)))
    assert progress == [(0, 2), (1, 2), (2, 2)]
    rows = db.get_transcripts(session_id)
    assert [row["text"] for row in rows] == ["repeat these words"] * 2
    assert [row["timestamp"] for row in rows] == [int(START.timestamp()), int(START.timestamp()) + 1]
    assert not processor.process_all(session_id)["microphone"]


def test_diarization_job_reads_compacted_spans(tmp_path, monkeypatch):
    import threading
    from types import SimpleNamespace

    from src.diarization import engine as diarization_engine
    from src.diarization import job

    class Found:
        def sort_by_start_time(self):
            return [SimpleNamespace(start=0.1, end=0.9)]

    def find(samples):
        assert samples.shape == (SAMPLE_RATE,)
        assert np.max(np.abs(samples)) > 0.1
        return Found()

    class Transcriber:
        def transcribe_array(self, samples, rate, label):
            assert rate == SAMPLE_RATE
            assert len(samples) == 12800
            assert label.startswith("mic/")
            return "speaker text"

    session = tmp_path / "session"
    write_chunk(session, START)
    assert compact_session(session).compacted
    monkeypatch.setattr(job.model_manager, "diarization_installed", lambda: True)
    monkeypatch.setattr(diarization_engine, "_load_models", lambda: (SimpleNamespace(process=find), None))
    monkeypatch.setattr(job, "index_session_content", lambda *args: None)
    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    session_id = db.create_session("Audio", START, status="stopped")
    count = job.run_diarization(db, session_id, session, lambda *args: None,
                                threading.Event(), engine=Transcriber())
    assert count == 1
    assert db.get_transcripts(session_id)[0]["text"] == "speaker text"
    assert not list((session / "audio").glob("*/*.wav"))


def test_session_guards_accept_wav_and_indexed_opus(tmp_path, monkeypatch):
    from src.app.session_manager import SessionManager

    manager = SessionManager(base_path=str(tmp_path / "sessions"),
                             db_path=str(tmp_path / "chronicle.db"))
    try:
        session_id = manager.db.create_session("Audio", START, status="stopped",
                                               transcription_status="transcribed")
        manager.db.add_transcript(session_id, START, "original text", "microphone")
        session = manager._get_session_path(session_id)
        monkeypatch.setattr(manager, "_transcribe_missing", lambda *args: 1)
        monkeypatch.setattr("src.app.session_manager.index_session_content", lambda *args: None)

        write_chunk(session, START)
        assert manager.diarization_refusal(session_id) is None
        assert manager.transcribe_session(session_id)["transcribed"] == 1

        assert compact_session(session).compacted
        assert manager.diarization_refusal(session_id) is None
        assert manager.transcribe_session(session_id)["transcribed"] == 1

        (session / "audio/mic.index.json").unlink()
        assert manager.diarization_refusal(session_id) == "Audio was removed to save space"

        (session / "audio/mic.opus").unlink()
        assert manager.diarization_refusal(session_id) == "Audio was removed to save space"
        with pytest.raises(ValueError, match="^Audio was removed to save space$"):
            manager.transcribe_session(session_id)
    finally:
        manager.close()
