"""Build a session's Markdown once and render it locally."""
from base64 import b64encode
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import re
import shutil
from string import Formatter
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import (QImage, QPageLayout, QPageSize, QPdfWriter,
                           QTextDocument, QTextListFormat)

FORMATS = {
    "md": "Markdown", "pdf": "PDF", "docx": "Word",
    "txt": "Plain text", "clipboard": "Copy to clipboard",
}
SECTIONS = {
    "summary": "Summary", "notes": "My notes", "action_items": "Action items",
    "transcript": "Transcript", "screenshots": "Screenshots",
}
DEFAULT_SECTIONS = ("summary", "notes", "action_items", "transcript")
DEFAULT_PATTERN = "{date} {title}"


def filename_stem(pattern, title, date, session_id=""):
    fields = {"title": title, "date": date, "id": str(session_id)}
    try:
        if not pattern.strip() or any(
            key is not None and (key not in fields or spec or conversion)
            for _, key, spec, conversion in Formatter().parse(pattern)
        ):
            raise ValueError
        name = pattern.format(**fields)
    except ValueError:
        raise ValueError("Use {date}, {title} or {id} in the filename pattern.") from None
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    name = name.encode("utf-8")[:160].decode("utf-8", errors="ignore").rstrip(" .")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", name.split(".")[0], re.I):
        name = "_" + name
    return name or f"Session {session_id}".strip()


def _table_exists(db, name):
    return db.connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone() is not None


def list_export_folders(db):
    if not _table_exists(db, "folders"):
        return []
    return db.connection.execute("SELECT id, name FROM folders ORDER BY name, id").fetchall()


def _literal(value):
    return re.sub(r"([\\`*_{}\[\]<>()#+.!|~&-])", r"\\\1", " ".join(str(value).split()))


@dataclass
class SessionExport:
    title: str
    date: str
    sections: dict[str, str]
    images: dict[str, Path] = field(default_factory=dict)

    def markdown(self, image_folder=""):
        parts = [f"# {_literal(self.title)}", self.date]
        for section, label in SECTIONS.items():
            if section in self.sections:
                body = self.sections[section]
                if section == "screenshots" and image_folder:
                    body = re.sub(r"\]\((screenshot-\d+\.png)\)",
                                  rf"]({image_folder}/\1)", body)
                parts.extend((f"## {label}", body))
        return "\n\n".join(parts) + "\n"


def load_session(db, session_id, selected):
    session = db.get_session(session_id)
    if session is None:
        raise ValueError("This session is no longer available.")
    started = datetime.fromtimestamp(session["start_time"])
    sections, images = {}, {}
    if {"summary", "action_items"}.intersection(selected):
        from ..app.pixel_widgets import parse_summary_sections

        summaries = {row["summary_type"]: row["content"] for row in db.get_summaries(session_id)}
        action_items = summaries.pop("action_items", "")
        summary = summaries.get("full") or next(reversed(summaries.values()), "")
        parsed = parse_summary_sections(summary)
        if not action_items:
            action_items = "\n\n".join(
                body for title, body in parsed if title.casefold() == "action items"
            )
        if "summary" in selected and summary:
            if any(title.casefold() == "action items" for title, _ in parsed):
                summary = "\n\n".join(
                    f"### {title}\n\n{body}" for title, body in parsed
                    if title.casefold() != "action items"
                )
            sections["summary"] = summary
        if "action_items" in selected:
            sections["action_items"] = action_items
    if "action_items" in selected and _table_exists(db, "action_items"):  # BU198
        rows = [dict(row) for row in db.list_action_items(session_id)]
        if rows:
            from ..summarization.action_items import items_markdown

            sections["action_items"] = items_markdown(rows, session["start_time"])

    if "notes" in selected and _table_exists(db, "session_notes"):
        notes = db.connection.execute(
            "SELECT text FROM session_notes WHERE session_id = ? ORDER BY timestamp, block_id",
            (session_id,),
        )
        sections["notes"] = "\n\n".join(row[0] for row in notes)

    if "transcript" in selected:
        names = {}
        if _table_exists(db, "session_speakers"):
            names = dict(db.connection.execute(
                "SELECT label, name FROM session_speakers WHERE session_id = ?", (session_id,)
            ).fetchall())
        lines = []
        for row in db.get_transcripts(session_id):
            speaker = row.get("speaker")
            label = f"Speaker {speaker}" if speaker is not None else {
                "mic": "Microphone", "microphone": "Microphone", "system": "System audio",
            }.get(row["source"], row["source"])
            label = names.get(speaker) or names.get(str(speaker)) or names.get(label) or label
            elapsed = max(0, int(row["timestamp"] - session["start_time"]))
            minutes, seconds = divmod(elapsed, 60)
            hours, minutes = divmod(minutes, 60)
            lines.append(f"**{hours:02d}:{minutes:02d}:{seconds:02d} · {_literal(label)}**  \n"
                         f"{_literal(row['text'])}")
        sections["transcript"] = "\n\n".join(lines)

    if "screenshots" in selected:
        shots = []
        for index, row in enumerate(db.get_screenshots(session_id), 1):
            path = Path(row["filepath"])
            name = f"screenshot-{index}.png"
            caption = f"Screenshot {index}"
            if row.get("description"):
                caption += f" — {row['description']}"
            if path.is_file():
                images[name] = path
                shots.append(f"{_literal(caption)}\n\n![{_literal(caption)}]({name})")
            else:
                shots.append(f"{_literal(caption)} (image file unavailable)")
        sections["screenshots"] = "\n\n".join(shots)

    for section in selected:
        if not sections.get(section, "").strip():
            label = "personal notes" if section == "notes" else SECTIONS[section].lower()
            sections[section] = f"No {label} available."
    return SessionExport(session["name"], started.date().isoformat(), sections, images)


class _ExportDocument(QTextDocument):
    def loadResource(self, resource_type, url):
        # Only screenshots explicitly included in the model may supply images.
        return None


def _document(model):
    doc = _ExportDocument()
    doc.setMarkdown(model.markdown())
    for name, path in model.images.items():
        image = QImage(str(path))
        if image.isNull():
            continue
        width = min(image.width(), 510)
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name),
                        image.scaledToWidth(width))
    return doc


def _plain_text(doc):
    # Qt represents inline images with object replacement characters.
    return "\n".join(line.replace("\ufffc", "").rstrip()
                     for line in doc.toPlainText().splitlines()).rstrip() + "\n"


def _word(doc, model, output):
    from docx import Document
    from docx.shared import Inches

    word = Document()
    block = doc.begin()
    while block.isValid():
        level = block.blockFormat().headingLevel()
        listing = block.textList()
        style = f"Heading {level}" if level else None
        if listing is not None:
            style = "List Bullet" if listing.format().style() in (
                QTextListFormat.Style.ListDisc, QTextListFormat.Style.ListCircle,
                QTextListFormat.Style.ListSquare,
            ) else "List Number"
        paragraph = word.add_paragraph(style=style)
        fragment = block.begin()
        while not fragment.atEnd():
            piece = fragment.fragment()
            fmt = piece.charFormat()
            if fmt.isImageFormat():
                path = model.images.get(fmt.toImageFormat().name())
                if path is not None:
                    paragraph.add_run().add_picture(str(path), width=Inches(5.9))
            else:
                run = paragraph.add_run(piece.text().replace("\u2028", "\n"))
                run.bold = True if fmt.fontWeight() >= 700 else None
                run.italic = True if fmt.fontItalic() else None
            fragment += 1
        block = block.next()
    word.save(str(output))


@contextmanager
def _atomic_output(target):
    with tempfile.TemporaryDirectory(prefix=".chronicle-export-", dir=target.parent) as folder:
        output = Path(folder) / target.name
        yield output
        output.replace(target)


def write_session(model, target, format_key):
    target = Path(target)
    if format_key == "md":
        assets = None
        try:
            if model.images:
                assets = Path(tempfile.mkdtemp(prefix="chronicle-screenshots-", dir=target.parent))
                for name, path in model.images.items():
                    shutil.copyfile(path, assets / name)
            with _atomic_output(target) as output:
                output.write_text(model.markdown(assets.name if assets else ""), encoding="utf-8")
        except Exception:
            if assets is not None:
                shutil.rmtree(assets)
            raise
        return

    doc = _document(model)
    with _atomic_output(target) as output:
        if format_key == "txt":
            output.write_text(_plain_text(doc), encoding="utf-8")
        elif format_key == "docx":
            _word(doc, model, output)
        elif format_key == "pdf":
            writer = QPdfWriter(str(output))
            writer.setTitle(model.title)
            writer.setResolution(72)
            writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                                             QPageLayout.Orientation.Portrait,
                                             QMarginsF(10, 10, 10, 10)))
            page = writer.pageLayout().paintRectPoints()
            doc.setPageSize(QSizeF(page.width(), page.height()))
            doc.print_(writer)
            del writer
            if not output.stat().st_size:
                raise OSError("The PDF could not be written.")
        else:
            raise ValueError(f"Unknown export format {format_key}")


def clipboard_content(model):
    doc = _document(model)
    html = doc.toHtml()
    for name, path in model.images.items():
        encoded = b64encode(path.read_bytes()).decode("ascii")
        html = html.replace(f'src="{name}"', f'src="data:image/png;base64,{encoded}"')
    return _plain_text(doc), html


def write_folder(db, folder_id, selected, pattern, target):
    if not _table_exists(db, "folders"):
        raise ValueError("Session folders are unavailable.")
    rows = db.connection.execute(
        "SELECT id FROM sessions WHERE folder_id = ? ORDER BY start_time, id", (folder_id,)
    ).fetchall()
    if not rows:
        raise ValueError("This folder has no sessions to export.")
    used = set()
    with _atomic_output(Path(target)) as output, ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for (session_id,) in rows:
            model = load_session(db, session_id, selected)
            stem = filename_stem(pattern, model.title, model.date, session_id)
            unique = stem
            suffix = 2
            while unique.casefold() in used:
                unique = f"{stem} ({suffix})"
                suffix += 1
            used.add(unique.casefold())
            assets = f"assets/session-{session_id}"
            archive.writestr(f"{unique}.md", model.markdown(assets))
            for name, path in model.images.items():
                archive.write(path, f"{assets}/{name}")
    return len(rows)
