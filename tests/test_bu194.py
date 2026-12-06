"""Session export from the database through each local renderer."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from docx import Document
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from src.app.window import MainWindow
from src.export import exporter
from src.storage.database import Database


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def session(tmp_path, qapp):
    db = Database(str(tmp_path / "test.db"))
    db.connect()
    start = datetime(2026, 12, 6, 10)
    session_id = db.create_session("Planning / Review", start, status="stopped")
    db.add_summary(session_id, "full", "## Key Points\n\nDiscussed release.\n\n"
                   "## Action Items\n\n- Send the draft.", "test")
    db.replace_diarized_transcripts(session_id, [{
        "speaker": 2, "source": "microphone", "text": "We agreed.",
        "timestamp": int((start + timedelta(seconds=12)).timestamp()),
    }])
    db.set_diarization(session_id, enabled=True, status="ready")

    image_file = tmp_path / "capture.png"
    image = QImage(30, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    assert image.save(str(image_file))
    with db.connection:
        db.connection.execute(
            "INSERT INTO screenshots (session_id, timestamp, filepath, description) VALUES (?, ?, ?, ?)",
            (session_id, start.timestamp(), str(image_file), "Release board"),
        )
    yield db, session_id
    db.disconnect()


@pytest.mark.parametrize(("section", "expected"), [
    ("summary", "Discussed release."),
    ("notes", "My private note"),
    ("action_items", "Send the draft."),
    ("transcript", "**00:00:12 · Ana**"),
    ("screenshots", "Release board"),
])
def test_markdown_only_includes_selected_sections(session, section, expected):
    db, session_id = session
    db.connection.executescript("""
        CREATE TABLE session_notes (session_id, block_id, text, timestamp, updated_at);
        CREATE TABLE session_speakers (session_id, label, name);
    """)
    db.connection.execute("INSERT INTO session_notes VALUES (?, 'a', 'My private note', 1, 1)",
                          (session_id,))
    db.connection.execute("INSERT INTO session_speakers VALUES (?, '2', 'Ana')", (session_id,))
    text = exporter.load_session(db, session_id, [section]).markdown()
    assert expected in text
    assert f"## {exporter.SECTIONS[section]}\n" in text
    for key, title in exporter.SECTIONS.items():
        if key != section:
            assert f"\n## {title}\n" not in text
    if section == "summary":
        assert "Send the draft." not in text


def test_existing_database_without_notes_or_names_still_exports(session):
    db, session_id = session
    assert not exporter.list_export_folders(db)
    model = exporter.load_session(db, session_id, ["notes", "transcript"])
    assert "No personal notes available." in model.markdown()
    assert "Speaker 2" in model.markdown()


def test_filename_pattern_is_portable():
    assert exporter.filename_stem(
        "{date} {title} ({id})", 'Review: "A/B"', "2026-12-06", 42
    ) == "2026-12-06 Review_ _A_B_ (42)"
    assert exporter.filename_stem("{title}", "CON", "") == "_CON"
    assert exporter.filename_stem("{title}", "...", "", 42) == "Session 42"
    assert len(exporter.filename_stem("{title}", "é" * 200, "").encode()) <= 160
    with pytest.raises(ValueError, match="filename pattern"):
        exporter.filename_stem("{title.__class__}", "Review", "")


def test_write_all_formats(session, tmp_path):
    db, session_id = session
    model = exporter.load_session(db, session_id, ["summary", "transcript", "screenshots"])
    # The app writes each format on the session job thread.
    with ThreadPoolExecutor(max_workers=1) as worker:
        for key in ("md", "docx", "pdf", "txt"):
            worker.submit(exporter.write_session, model, tmp_path / f"export.{key}", key).result()

    markdown = (tmp_path / "export.md").read_text()
    assets = next(tmp_path.glob("chronicle-screenshots-*"))
    assert f"({assets.name}/screenshot-1.png)" in markdown
    assert (assets / "screenshot-1.png").is_file()

    word = Document(tmp_path / "export.docx")
    assert word.paragraphs[0].text == "Planning / Review"
    assert "Speaker 2" in "\n".join(paragraph.text for paragraph in word.paragraphs)
    assert len(word.inline_shapes) == 1

    pdf = (tmp_path / "export.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert b"/Subtype /Image" in pdf
    assert pdf.rstrip().endswith(b"%%EOF")
    text = (tmp_path / "export.txt").read_text()
    assert "Discussed release." in text
    assert "Release board" in text
    assert "\ufffc" not in text
    plain, html = exporter.clipboard_content(model)
    assert plain == text
    assert "data:image/png;base64," in html


def test_folder_zip_includes_only_members_and_preserves_screenshot_links(session, tmp_path):
    db, session_id = session
    db.connection.executescript("""
        CREATE TABLE folders (id INTEGER PRIMARY KEY, name);
        INSERT INTO folders VALUES (1, 'Project'), (2, 'Empty');
        ALTER TABLE sessions ADD COLUMN folder_id INTEGER;
    """)
    other = db.create_session("External", datetime(2026, 12, 6), status="stopped")
    duplicate = db.create_session("Planning / Review", datetime(2026, 12, 6, 11), status="stopped")
    db.connection.execute("UPDATE sessions SET folder_id = 1 WHERE id IN (?, ?)",
                          (session_id, duplicate))
    db.add_summary(other, "full", "Outside this folder.", "test")
    target = tmp_path / "folder.zip"
    assert exporter.write_folder(db, 1, ["screenshots"], "{title}", target) == 2
    with ZipFile(target) as archive:
        asset = f"assets/session-{session_id}/screenshot-1.png"
        assert sorted(archive.namelist()) == sorted([
            "Planning _ Review.md", "Planning _ Review (2).md", asset,
        ])
        assert f"({asset})" in archive.read("Planning _ Review.md").decode()
    with pytest.raises(ValueError, match="no sessions"):
        exporter.write_folder(db, 2, ["summary"], "{title}", target)
    with ZipFile(target) as archive:
        assert archive.testzip() is None


def test_session_export_uses_selected_sections_and_submits_work(session, tmp_path):
    db, session_id = session
    target = tmp_path / "chosen.md"
    host = SimpleNamespace(
        _choose_export_options=lambda parent: ("md", ("transcript",)),
        _export_pattern=lambda: "{date} {title}",
        _choose_export_file=lambda parent, stem, extension: str(target),
        _submit_export=lambda work, path: work(),
        session_manager=SimpleNamespace(db=db),
    )
    MainWindow._export_session(host, db.get_session(session_id), None)
    text = target.read_text()
    assert "Speaker 2" in text
    assert "Discussed release." not in text
