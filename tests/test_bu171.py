"""BU171 - Storage & Performance settings page and disk usage totals."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src import paths
from src.app import settings_dialog as sd
from src.storage.usage import Usage, format_bytes, total_usage
from tests.test_bu128 import SettingsHarness, _no_key

_app = QApplication.instance() or QApplication([])


def _write(path: Path, size: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


class UsageTests(unittest.TestCase):
    def test_totals_per_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "sessions/1/audio/mic/a.wav", 100)
            _write(root / "sessions/1/audio/system/b.wav", 50)
            _write(root / "sessions/2/audio/mic/c.wav", 25)
            _write(root / "sessions/1/screenshots/s.png", 40)
            _write(root / "sessions/1/notes/doc.pdf", 7)
            _write(root / "chronicle.db", 300)
            _write(root / "chronicle.db-wal", 3)
            _write(root / "models/parakeet/m.bin", 1000)
            _write(root / "preferences.json", 9)  # not counted in any category
            usage = total_usage(root)
            self.assertEqual(usage, Usage(audio=175, screenshots=40, documents=7,
                                          database=303, models=1000))
            self.assertEqual(usage.total, 1525)

    def test_missing_folders_count_as_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(total_usage(Path(tmp)).total, 0)
            self.assertEqual(total_usage(Path(tmp) / "nope"), Usage())

    def test_format_bytes(self):
        self.assertEqual(format_bytes(512), "512 bytes")
        self.assertEqual(format_bytes(1536), "1.5 KB")
        self.assertEqual(format_bytes(int(1.2 * 1024 ** 3)), "1.2 GB")


class StoragePageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        _write(Path(self.tmp.name) / "chronicle.db", 2048)
        self.win = SettingsHarness()
        self.patch = mock.patch.object(paths, "data_dir", return_value=Path(self.tmp.name))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.win.deleteLater()
        self.tmp.cleanup()

    def _open(self):
        with _no_key():
            return sd.SettingsDialog(self.win)

    def test_page_sits_between_audio_and_model(self):
        pages = sd.SettingsDialog.PAGES
        i = pages.index("Storage & Performance")
        self.assertEqual(pages[i - 1], "Audio")
        self.assertEqual(pages[i + 1], "AI")  # BU186: "Model" + "API Key" became "AI"

    def test_shows_real_total_and_folder(self):
        dialog = self._open()
        dialog.select_page("Storage & Performance")
        dialog._usage_thread.wait(5000)
        for _ in range(20):
            _app.processEvents()
        self.assertEqual(dialog.storage_total_label.text(), "Chronicle is using 2.0 KB on disk")
        self.assertIn("Database 2.0 KB", dialog.storage_breakdown_label.text())
        self.assertEqual(dialog.storage_open_button.toolTip(), self.tmp.name)
        dialog.deleteLater()

    def test_measuring_does_not_block_opening(self):
        import src.storage.usage as usage_mod
        real = usage_mod.total_usage

        def slow(folder):
            time.sleep(0.5)
            return real(folder)

        with mock.patch.object(usage_mod, "total_usage", slow):
            start = time.monotonic()
            dialog = self._open()
            self.assertLess(time.monotonic() - start, 0.4)
            self.assertEqual(dialog.storage_total_label.text(), "Measuring disk usage...")
            dialog._usage_thread.wait(5000)
        _app.processEvents()
        dialog.deleteLater()

    def test_failure_is_plain_language(self):
        dialog = self._open()
        dialog._usage_thread.wait(5000)
        dialog._on_usage_measured(None)
        self.assertIn("Could not measure", dialog.storage_total_label.text())
        dialog.deleteLater()


class PreferenceHelperTests(unittest.TestCase):
    def test_get_and_set_preference(self):
        win = SettingsHarness()
        store = {"a": 1}
        win._read_preferences = lambda: dict(store)
        win._update_preferences = store.update
        self.assertEqual(win._get_preference("a"), 1)
        self.assertEqual(win._get_preference("missing", "dflt"), "dflt")
        win._set_preference("b", 2)
        self.assertEqual(store["b"], 2)
        win.deleteLater()


if __name__ == "__main__":
    unittest.main()
