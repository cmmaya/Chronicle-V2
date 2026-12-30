"""BU172 - compress session audio after recording."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src import paths
from src.audio import compactor
from src.app.session_manager import SessionManager

T0 = datetime(2026, 1, 1, 10, 0, 0)
RATE = 16000


def _tone(seconds, freq=300.0, phase_start=0.0):
    t = phase_start + np.arange(int(seconds * RATE)) / RATE
    return (np.sin(2 * np.pi * freq * t) * 8000).astype(np.int16)


def write_live_chunks(source_dir: Path, count: int, new_seconds=5.0, overlap=1.0, source="mic", skip=()):
    """Chunks as the recorder writes them: each file starts ``overlap`` seconds
    before its timestamps (except the first), and JSON metadata sits beside it."""
    source_dir.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        start = T0 + timedelta(seconds=i * new_seconds)
        end = start + timedelta(seconds=new_seconds)
        if i in skip:
            continue
        lead = 0.0 if i == 0 else overlap
        wav = source_dir / f"{start:%Y%m%d_%H%M%S}_{end:%Y%m%d_%H%M%S}.wav"
        sf.write(str(wav), _tone(new_seconds + lead, phase_start=i * new_seconds - lead), RATE, subtype="PCM_16")
        meta = {"source": source, "chunk_id": f"{source}_{start:%Y%m%d_%H%M%S}_chunk",
                "timestamp_start": start.isoformat(), "timestamp_end": end.isoformat(),
                "file_path": str(wav)}
        (source_dir / f"{meta['chunk_id']}.json").write_text(json.dumps(meta))


class CompactorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.session = Path(self.tmp.name) / "session_001"
        self.audio = self.session / "audio"

    def tearDown(self):
        self.tmp.cleanup()

    def test_overlap_is_removed_from_total_duration(self):
        write_live_chunks(self.audio / "mic", 6)  # 6 x 5 s new audio, 1 s overlap each
        result = compactor.compact_session(self.session)
        self.assertTrue(result.compacted)
        index = json.loads((self.audio / "mic.index.json").read_text())
        self.assertAlmostEqual(index["duration"], 30.0, places=2)
        self.assertLess(abs(compactor._opus_duration(self.audio / "mic.opus") - 30.0), 0.5)

    def test_index_maps_chunk_timestamps_to_offsets(self):
        write_live_chunks(self.audio / "mic", 4)
        compactor.compact_session(self.session)
        chunks = json.loads((self.audio / "mic.index.json").read_text())["chunks"]
        self.assertEqual(len(chunks), 4)
        for i, entry in enumerate(chunks):
            self.assertAlmostEqual(entry["offset"], i * 5.0, places=2)
            self.assertAlmostEqual(entry["duration"], 5.0, places=2)
            self.assertEqual(entry["start"], (T0 + timedelta(seconds=5 * i)).isoformat())
            self.assertEqual(entry["end"], (T0 + timedelta(seconds=5 * i + 5)).isoformat())

    def test_wavs_and_metadata_removed_after_success(self):
        write_live_chunks(self.audio / "mic", 3)
        write_live_chunks(self.audio / "system", 3, source="system")
        result = compactor.compact_session(self.session)
        self.assertEqual({s.source for s in result.sources}, {"mic", "system"})
        for source in ("mic", "system"):
            self.assertEqual(list((self.audio / source).glob("*")), [])
            self.assertTrue((self.audio / f"{source}.opus").exists())
        self.assertFalse(list(self.audio.glob("*.part")))

    def test_gap_from_skipped_silent_chunk_is_not_padded(self):
        write_live_chunks(self.audio / "mic", 4, skip=(2,))
        compactor.compact_session(self.session)
        chunks = json.loads((self.audio / "mic.index.json").read_text())["chunks"]
        self.assertEqual([c["offset"] for c in chunks], [0.0, 5.0, 10.0])

    def test_imported_chunks_without_overlap_keep_all_audio(self):
        folder = self.audio / "mic"
        folder.mkdir(parents=True)
        for i in range(3):
            start = T0 + timedelta(seconds=i * 30)
            end = start + timedelta(seconds=30.4)  # name truncates to whole seconds
            name = f"{start:%Y%m%d_%H%M%S}_{end:%Y%m%d_%H%M%S}_import.wav"
            sf.write(str(folder / name), _tone(30.4), RATE, subtype="PCM_16")
        compactor.compact_session(self.session)
        index = json.loads((self.audio / "mic.index.json").read_text())
        self.assertAlmostEqual(index["duration"], 91.2, places=1)

    def test_wavs_kept_when_verification_fails(self):
        write_live_chunks(self.audio / "mic", 3)
        with mock.patch.object(compactor, "_opus_duration", return_value=1.0):
            result = compactor.compact_session(self.session)
        self.assertFalse(result.compacted)
        self.assertTrue(result.errors)
        self.assertEqual(len(list((self.audio / "mic").glob("*.wav"))), 3)
        self.assertFalse((self.audio / "mic.opus").exists())
        self.assertFalse((self.audio / "mic.index.json").exists())
        self.assertFalse(list(self.audio.glob("*.part")))

    def test_wavs_kept_when_encoding_crashes(self):
        write_live_chunks(self.audio / "mic", 3)
        with mock.patch.object(compactor, "_encode_opus", side_effect=OSError("disk full")):
            result = compactor.compact_session(self.session)
        self.assertTrue(result.errors)
        self.assertEqual(len(list((self.audio / "mic").glob("*.wav"))), 3)

    def test_rerun_after_interrupted_delete_removes_leftover_wavs(self):
        write_live_chunks(self.audio / "mic", 3)
        with mock.patch.object(compactor, "_delete_chunks"):  # crash before deleting
            compactor.compact_session(self.session)
        self.assertEqual(len(list((self.audio / "mic").glob("*.wav"))), 3)
        result = compactor.compact_session(self.session)
        self.assertEqual(list((self.audio / "mic").glob("*.wav")), [])
        self.assertEqual(result.sources[0].skipped, "already compacted")

    def test_newer_chunks_after_compaction_are_kept(self):
        write_live_chunks(self.audio / "mic", 2)
        compactor.compact_session(self.session)
        later = T0 + timedelta(seconds=100)
        sf.write(str(self.audio / "mic" / f"{later:%Y%m%d_%H%M%S}_{later:%Y%m%d_%H%M%S}.wav"),
                 _tone(2), RATE, subtype="PCM_16")
        compactor.compact_session(self.session)
        self.assertEqual(len(list((self.audio / "mic").glob("*.wav"))), 1)

    def test_one_hour_balanced_is_small(self):
        # 60 s of speech-like noise scaled to an hour: size is linear in time.
        folder = self.audio / "mic"
        folder.mkdir(parents=True)
        rng = np.random.default_rng(1)
        samples = (rng.standard_normal(60 * RATE) * 2000).astype(np.int16)
        start, end = T0, T0 + timedelta(seconds=60)
        sf.write(str(folder / f"{start:%Y%m%d_%H%M%S}_{end:%Y%m%d_%H%M%S}.wav"), samples, RATE,
                 subtype="PCM_16")
        compactor.compact_session(self.session, compactor.bitrate_for("balanced"))
        per_hour = (self.audio / "mic.opus").stat().st_size * 60
        self.assertLessEqual(per_hour, 15 * 1024 * 1024)

    def test_quality_bitrates(self):
        self.assertEqual(compactor.bitrate_for("small"), 16000)
        self.assertEqual(compactor.bitrate_for("balanced"), 24000)
        self.assertEqual(compactor.bitrate_for("high"), 32000)
        self.assertEqual(compactor.bitrate_for("nonsense"), 24000)

    def test_session_without_audio_is_a_no_op(self):
        self.assertEqual(compactor.compact_session(self.session).sources, [])


class SessionManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.prefs = root / "preferences.json"
        patch = mock.patch.object(paths, "preferences_path", return_value=self.prefs)
        patch.start()
        self.addCleanup(patch.stop)
        self.mgr = SessionManager(base_path=str(root / "sessions"), db_path=str(root / "c.db"))
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.mgr.close)
        self.sid = self.mgr.db.create_session("S", T0, status="stopped")
        write_live_chunks(self.mgr._get_session_path(self.sid) / "audio" / "mic", 3)

    def _wavs(self):
        return list((self.mgr._get_session_path(self.sid) / "audio" / "mic").glob("*.wav"))

    def test_enabled_by_default_and_runs_on_finalize(self):
        self.assertTrue(self.mgr.compaction_enabled())
        outcome = self.mgr.finalize_session(self.sid)
        self.assertTrue(outcome["compacted"])
        self.assertEqual(self._wavs(), [])
        self.assertTrue((self.mgr._get_session_path(self.sid) / "audio" / "mic.opus").exists())

    def test_disabled_preference_skips_the_job(self):
        self.prefs.write_text(json.dumps({"compress_audio_after_session": False}))
        outcome = self.mgr.finalize_session(self.sid)
        self.assertFalse(outcome["compacted"])
        self.assertEqual(len(self._wavs()), 3)

    def test_quality_preference_sets_bitrate(self):
        self.prefs.write_text(json.dumps({"audio_compression_quality": "high"}))
        self.assertEqual(self.mgr._compaction_bitrate(), 32000)

    def test_compact_existing_sessions(self):
        self.prefs.write_text(json.dumps({"compress_audio_after_session": False}))
        self.mgr.finalize_session(self.sid)
        seen = []
        summary = self.mgr.compact_existing_sessions(lambda d, t: seen.append((d, t)))
        self.assertEqual(summary["sessions"], 1)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(seen, [(1, 1)])
        self.assertEqual(self._wavs(), [])
        again = self.mgr.compact_existing_sessions()
        self.assertEqual(again["sessions"], 0)


class SettingsTests(unittest.TestCase):
    def test_audio_files_controls_exist_and_persist(self):
        from PySide6.QtWidgets import QApplication
        from src.app import settings_dialog as sd
        from tests.test_bu128 import SettingsHarness, _no_key
        _app = QApplication.instance() or QApplication([])
        win = SettingsHarness()
        store = {}
        win._read_preferences = lambda: dict(store)
        win._update_preferences = store.update
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(paths, "data_dir", return_value=Path(tmp)):
            with _no_key():
                dialog = sd.SettingsDialog(win)
            self.assertTrue(dialog.compress_toggle.isChecked())
            self.assertEqual(dialog.quality_combo.currentData(), "balanced")
            dialog.compress_toggle.toggle()
            dialog.quality_combo.setCurrentIndex(dialog.quality_combo.findData("small"))
            self.assertEqual(store["compress_audio_after_session"], False)
            self.assertEqual(store["audio_compression_quality"], "small")
            dialog.compact_button.click()  # no session manager yet: plain-language message
            self.assertIn("starting", dialog.compact_status_label.text())
            dialog._usage_thread.wait(5000)
            dialog.deleteLater()
        win.deleteLater()


if __name__ == "__main__":
    unittest.main()
