"""Screenshot formats, persistent filmstrip cache, and PNG conversion."""

import base64
import json
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtGui import QImage

from src.screenshots import capture, thumbnails
from src.screenshots.context_generator import ScreenshotContextGenerator
from src.storage.database import Database


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def image():
    screenshot = QImage(1200, 720, QImage.Format_RGB32)
    screenshot.fill(0xff192448)
    return screenshot


@pytest.mark.parametrize(("preference", "extension", "magic"), [
    (None, ".webp", b"RIFF"),
    ("png", ".png", b"\x89PNG"),
    ("jpeg", ".jpg", b"\xff\xd8"),
])
def test_capture_uses_preferences_and_tracks_actual_path(
    tmp_path, monkeypatch, db, image, preference, extension, magic
):
    if extension == ".webp" and capture.screenshot_format("webp") != "WEBP":
        pytest.skip("Qt WebP encoder unavailable")
    prefs = tmp_path / "preferences.json"
    monkeypatch.setattr(capture.paths, "preferences_path", lambda: prefs)
    if preference is not None:
        prefs.write_text(json.dumps({"screenshot_format": preference, "screenshot_quality": 84}))
    session_id = db.create_session("Demo", datetime.now(), status="stopped")
    camera = capture.ScreenshotCapture(str(tmp_path), db)
    path = Path(camera.import_image(image, session_id=session_id))
    assert path.suffix == extension
    assert path.read_bytes().startswith(magic)
    assert QImage(str(path)).size() == image.size()
    assert db.get_screenshots(session_id)[0]["filepath"] == str(path)
    assert thumbnails.thumbnail_path(path).exists()


def test_webp_falls_back_to_jpeg(tmp_path, monkeypatch, image):
    monkeypatch.setattr(capture.paths, "preferences_path", lambda: tmp_path / "missing.json")

    class Writer:
        @staticmethod
        def supportedImageFormats():
            return [b"jpeg", b"png"]

    monkeypatch.setattr(capture, "QImageWriter", Writer)
    path = Path(capture.ScreenshotCapture(str(tmp_path)).import_image(image))
    assert path.suffix == ".jpg"
    assert path.read_bytes().startswith(b"\xff\xd8")


def test_thumbnail_cache_reuses_image_without_source_decode(tmp_path, monkeypatch, image):
    source = tmp_path / "screenshot.png"
    assert image.save(str(source))
    thumbnail = thumbnails.get_thumbnail(source)
    assert thumbnail.width() == 256
    assert thumbnail.height() == 153
    cache = thumbnails.thumbnail_path(source)
    cached_mtime = cache.stat().st_mtime_ns

    def fail(*args):
        pytest.fail("The source image was decoded despite the thumbnail cache")

    monkeypatch.setattr(thumbnails, "QImageReader", fail)
    assert thumbnails.get_thumbnail(source).size() == thumbnail.size()
    assert cache.stat().st_mtime_ns == cached_mtime


def stored_png(tmp_path, db, image):
    path = tmp_path / "screen.png"
    assert image.save(str(path), "PNG", 100)
    session_id = db.create_session("Demo", datetime.now(), status="stopped")
    db.connection.execute(
        "INSERT INTO screenshots (session_id, timestamp, filepath, description) VALUES (?, ?, ?, ?)",
        (session_id, 12345, str(path), "Slide"),
    )
    db.connection.commit()
    return path, session_id


def test_conversion_keeps_id_description_and_vision_support(tmp_path, db, image, monkeypatch):
    source, session_id = stored_png(tmp_path, db, image)
    before = db.get_screenshots(session_id)[0]
    thumbnails.get_thumbnail(source)
    description = source.with_name("description_screen.txt")
    description.write_text("Slide")

    result = capture.convert_existing_screenshots(db, "webp", 90)

    assert result["converted"] == 1
    assert result["bytes_saved"] > 0
    assert result["failed"] == 0
    assert not source.exists()
    assert not thumbnails.thumbnail_path(source).exists()
    assert description.read_text() == "Slide"
    row = db.get_screenshots(session_id)[0]
    assert (row["id"], row["description"], row["timestamp"]) == (
        before["id"], before["description"], before["timestamp"],
    )
    target = Path(row["filepath"])
    assert target.stem == source.stem
    assert thumbnails.thumbnail_path(target).exists()
    assert capture.convert_existing_screenshots(db, "webp", 90)["converted"] == 0

    class VisionClient:
        def __init__(self, *, model, task):
            assert task == "vision"

        def chat(self, *, messages):
            uri = messages[0]["content"][1]["image_url"]["url"]
            header, data = uri.split(",", 1)
            assert header == ("data:image/webp;base64" if target.suffix == ".webp"
                              else "data:image/jpeg;base64")
            assert QImage.fromData(base64.b64decode(data)).size() == image.size()
            return json.dumps({"image_description": "A slide", "visible_text": ["Agenda"]})

    monkeypatch.setattr("src.assistant.openrouter_client.OpenRouterClient", VisionClient)
    context = ScreenshotContextGenerator(database=db).generate_context(str(target))
    assert context["visible_text"] == ["Agenda"]
    assert "Agenda" in db.get_screenshots(session_id)[0]["visible_text"]


def test_conversion_does_not_overwrite_existing_target(tmp_path, db, image):
    source, session_id = stored_png(tmp_path, db, image)
    target = source.with_suffix(".jpg")
    target.write_bytes(b"existing")
    result = capture.convert_existing_screenshots(db, "jpeg", 90)
    assert result["failed"] == 1
    assert source.exists()
    assert target.read_bytes() == b"existing"
    assert db.get_screenshots(session_id)[0]["filepath"] == str(source)


def test_conversion_retains_png_when_it_is_already_smaller(tmp_path, db):
    image = QImage(2, 2, QImage.Format_RGB32)
    image.fill(0xff192448)
    source, session_id = stored_png(tmp_path, db, image)

    result = capture.convert_existing_screenshots(db, "jpeg", 90)

    assert result == {"converted": 0, "skipped": 1, "failed": 0, "bytes_saved": 0}
    assert source.exists()
    assert db.get_screenshots(session_id)[0]["filepath"] == str(source)
    assert not source.with_suffix(".jpg").exists()


def test_settings_persists_choices_and_queues_confirmed_conversion(tmp_path, db, image, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication, QMessageBox, QVBoxLayout, QWidget

    from src.app.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    source, session_id = stored_png(tmp_path, db, image)
    prefs = {}
    jobs = []
    host = QWidget()
    layout = QVBoxLayout(host)
    window = SimpleNamespace(
        _get_preference=prefs.get,
        _set_preference=prefs.__setitem__,
        _post_to_ui=lambda callback: callback(),
        session_manager=SimpleNamespace(db=db, submit_job=lambda *job: jobs.append(job)),
    )
    card = SimpleNamespace(_window=window)
    card._convert_existing_screenshots = lambda: SettingsDialog._convert_existing_screenshots(card)
    SettingsDialog._build_screenshot_card(card, layout)

    combo = card.screenshot_format_combo
    assert combo.currentData() == "webp"
    assert card.screenshot_quality_slider.value() == 90
    combo.setCurrentIndex(combo.findData("png"))
    assert not card.screenshot_quality_slider.isEnabled()
    assert not card.convert_screenshots_button.isEnabled()
    combo.setCurrentIndex(combo.findData("jpeg"))
    card.screenshot_quality_slider.setValue(78)
    assert prefs == {"screenshot_format": "jpeg", "screenshot_quality": 78}

    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.No)
    card.convert_screenshots_button.click()
    assert not jobs
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    card.convert_screenshots_button.click()
    assert len(jobs) == 1
    assert source.exists()
    assert not card.convert_screenshots_button.isEnabled()

    _, run, done = jobs.pop()
    done(run(), None)
    assert card.convert_screenshots_button.isEnabled()
    assert "Converted 1" in card.screenshot_conversion_status.text()
    assert Path(db.get_screenshots(session_id)[0]["filepath"]).suffix == ".jpg"
    host.deleteLater()
    app.processEvents()
