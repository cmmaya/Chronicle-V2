"""Settings controls and editor for session summary templates."""

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from ..rag.indexer import index_session_content
from ..summarization.templates import (
    export_template, generate_template_summary, import_template, validate_template,
)
from .session_manager import SessionManager

logger = logging.getLogger(__name__)


class TemplateSessionManager(SessionManager):
    """Apply template defaults to both automatic and on-demand summaries."""

    def _summarize(self, session_id):
        record = self.db.resolve_summary_template(session_id)
        if record["builtin"] == "full" and not any(
            summary["summary_type"].startswith("template:")
            for summary in self.db.get_summaries(session_id)
        ):
            return super()._summarize(session_id)
        return self._store_summary_with_template(session_id, record)

    def summarize_with_template(self, session_id, template_id):
        record = self.db.get_template(template_id)
        if record is None:
            raise ValueError("This template was deleted. Reopen the summary and choose another template.")
        return self._store_summary_with_template(session_id, record)

    def _store_summary_with_template(self, session_id, record):
        result = generate_template_summary(self.db, session_id, record)
        result["summary_id"] = self.db.store_template_summary(
            session_id, record["id"], result["content"], result["model_used"],
        )
        result["session_id"] = session_id
        try:
            index_session_content(self.db, session_id)
        except Exception:
            logger.exception("Could not index summary for session %s", session_id)
            self._update_status("Summary saved. Search indexing failed.", is_error=True)
        return result


def fill_template_combo(combo, templates, selected=None, fallback=None):
    combo.clear()
    if fallback:
        combo.addItem(fallback, None)
    for record in templates:
        label = f"{record['icon']} {record['name']}".strip()
        combo.addItem(label, record["id"])
    combo.setCurrentIndex(max(0, combo.findData(selected)))


class TemplateEditor(QDialog):
    def __init__(self, window, record, parent):
        super().__init__(parent)
        self.window = window
        self.record = record
        self.saved_id = None
        readonly = bool(record.get("builtin"))
        self.setWindowTitle("Built-in template" if readonly else "Edit template")
        self.resize(560, 560)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit(record.get("name", ""))
        self.icon = QLineEdit(record.get("icon", ""))
        self.icon.setPlaceholderText("Optional emoji or symbol")
        self.instructions = QPlainTextEdit(record.get("instructions", ""))
        self.instructions.setPlaceholderText("Describe what the summary should include.")
        self.sections = QPlainTextEdit("\n".join(section["title"] for section in record.get("sections", [])))
        self.sections.setPlaceholderText("Optional. Enter one heading per line.")
        self.example = QPlainTextEdit(record.get("example_output", ""))
        self.example.setPlaceholderText("Optional. Show what a finished summary should look like.")
        for label, field in (
            ("&Name", self.name), ("&Icon", self.icon), ("&Instructions", self.instructions),
            ("&Sections", self.sections), ("&Example output", self.example),
        ):
            field.setReadOnly(readonly)
            form.addRow(label, field)

        preview_note = QLabel("Preview sends the transcript to the AI service configured in Settings.")
        preview_note.setWordWrap(True)
        layout.addWidget(preview_note)
        self.try_button = QPushButton("Try on a session")
        self.try_button.clicked.connect(self.preview)
        layout.addWidget(self.try_button)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Close if readonly else QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        # One title per line; a title that already exists keeps its section.
        existing = {section["title"]: section for section in self.record.get("sections", [])}
        sections = [existing.get(line.strip(), line) for line in self.sections.toPlainText().splitlines()]
        return validate_template({
            "name": self.name.text(), "icon": self.icon.text(),
            "instructions": self.instructions.toPlainText(),
            "sections": sections,
            "example_output": self.example.toPlainText(),
        })

    def save(self):
        try:
            self.saved_id = self.window.session_manager.db.save_template(
                self.values(), self.record.get("id"),
            )
        except Exception as error:
            show_template_error(self, error)
        else:
            self.accept()

    def preview(self):
        manager = self.window.session_manager
        try:
            record = self.record if self.record.get("builtin") else self.values()
            record = {**record, "builtin": record.get("builtin")}
            sessions = [row for row in manager.db.list_sessions()
                        if row["transcription_status"] == "transcribed"]
        except Exception as error:
            show_template_error(self, error)
            return
        if not sessions:
            QMessageBox.information(self, "Try on a session", "Transcribe a session first.")
            return
        labels = {f"{row['name']} (#{row['id']})": row["id"] for row in sessions}
        label, ok = QInputDialog.getItem(self, "Try on a session", "Session",
                                        list(labels), editable=False)
        if not ok:
            return
        session_id = labels[label]
        self.try_button.setEnabled(False)
        self.try_button.setText("Generating preview…")

        def done(result, error):
            def apply():
                if not isValid(self) or not self.isVisible():
                    return
                self.try_button.setEnabled(True)
                self.try_button.setText("Try on a session")
                if error is not None:
                    show_template_error(self, error)
                    return
                preview = QDialog(self)
                preview.setWindowTitle("Template preview")
                preview.resize(640, 480)
                layout = QVBoxLayout(preview)
                layout.addWidget(QLabel("Preview only. The session summary stays as saved."))
                output = QPlainTextEdit(result["content"])
                output.setReadOnly(True)
                layout.addWidget(output)
                close = QPushButton("Close")
                close.clicked.connect(preview.accept)
                layout.addWidget(close)
                preview.exec()
            self.window._post_to_ui(apply)

        try:
            manager.submit_job("preview summary template",
                               lambda: generate_template_summary(manager.db, session_id, record),
                               done)
        except Exception as error:
            self.try_button.setEnabled(True)
            self.try_button.setText("Try on a session")
            show_template_error(self, error)


def show_template_error(parent, error):
    if isinstance(error, ValueError):
        message = str(error)
    else:
        logger.warning("Template operation failed: %s", error)
        message = "The template operation failed. Check the selected file or your AI settings and try again."
    QMessageBox.warning(parent, "Templates", message)


class TemplatesPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.db = window.session_manager.db
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.library = QComboBox()
        form.addRow("&Template", self.library)
        self.global_default = QComboBox()
        self.global_default.setToolTip("Use this template unless the session's folder has its own default.")
        form.addRow("&Global default", self.global_default)
        self.folder = QComboBox()
        self.folder.setToolTip("Choose the folder whose default template you want to change.")
        form.addRow("&Folder", self.folder)
        self.folder_default = QComboBox()
        self.folder_default.setToolTip("Use this template for summaries in the selected folder.")
        form.addRow("Folder &default", self.folder_default)
        for actions in (
            (("New", self.new), ("View / Edit", self.edit), ("Duplicate", self.duplicate),
             ("Delete", self.delete)),
            (("Import JSON", self.import_file), ("Export JSON", self.export_file)),
        ):
            row = QHBoxLayout()
            for label, handler in actions:
                button = QPushButton(label)
                button.clicked.connect(handler)
                row.addWidget(button)
                if label == "Delete":
                    self.delete_button = button
            row.addStretch()
            layout.addLayout(row)
        self.refresh()
        self.library.currentIndexChanged.connect(self.update_actions)
        self.folder.currentIndexChanged.connect(self.refresh_folder_default)
        self.global_default.activated.connect(lambda: self.save_default())
        self.folder_default.activated.connect(lambda: self.save_default(self.folder.currentData()))

    def refresh(self, selected=None):
        self.templates = self.db.list_templates()
        fill_template_combo(self.library, self.templates, selected)
        fill_template_combo(self.global_default, self.templates, self.db.get_default_template_id())
        folder_id = self.folder.currentData()
        self.folder.blockSignals(True)
        self.folder.clear()
        for folder in self.db.list_folders():
            self.folder.addItem(folder["name"], folder["id"])
        self.folder.setCurrentIndex(max(0, self.folder.findData(folder_id)))
        self.folder.blockSignals(False)
        self.refresh_folder_default()
        self.update_actions()

    def refresh_folder_default(self):
        folder_id = self.folder.currentData()
        folder = self.db.get_folder(folder_id) if folder_id is not None else None
        fill_template_combo(self.folder_default, self.templates,
                            folder["default_template_id"] if folder else None,
                            "Use global default")
        self.folder_default.setEnabled(folder is not None)

    def save_default(self, folder_id=None):
        combo = self.global_default if folder_id is None else self.folder_default
        try:
            self.db.set_default_template(combo.currentData(), folder_id)
        except Exception as error:
            show_template_error(self, error)
            self.refresh(self.library.currentData())

    def selected(self):
        return self.db.get_template(self.library.currentData())

    def update_actions(self):
        record = self.selected()
        self.delete_button.setEnabled(bool(record and not record["builtin"]))

    def open_editor(self, record):
        editor = TemplateEditor(self.window, record, self)
        if editor.exec():
            self.refresh(editor.saved_id)
        editor.deleteLater()

    def new(self):
        self.open_editor({})

    def edit(self):
        record = self.selected()
        if record:
            self.open_editor(record)

    def duplicate(self):
        record = self.selected()
        if record:
            self.open_editor({**record, "id": None, "builtin": None,
                              "name": f"{record['name']} copy"})

    def delete(self):
        record = self.selected()
        if not record or record["builtin"]:
            return
        if QMessageBox.question(
            self, "Delete template", f"Delete {record['name']}? Saved summaries will be kept.",
        ) != QMessageBox.Yes:
            return
        try:
            self.db.delete_template(record["id"])
            self.refresh()
        except Exception as error:
            show_template_error(self, error)

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import template", "", "Template JSON (*.json)")
        if path:
            try:
                self.refresh(self.db.save_template(import_template(Path(path))))
            except (OSError, ValueError):
                QMessageBox.warning(self, "Templates", "Could not load the template. Choose a valid template JSON file.")
            except Exception as error:
                show_template_error(self, error)

    def export_file(self):
        record = self.selected()
        if not record:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export template", "", "Template JSON (*.json)")
        if path:
            destination = Path(path)
            if destination.suffix.lower() != ".json":
                destination = destination.with_suffix(".json")
                if destination.exists() and QMessageBox.question(
                    self, "Replace file", f"Replace {destination.name}?",
                ) != QMessageBox.Yes:
                    return
            try:
                export_template(destination, record)
            except OSError:
                QMessageBox.warning(self, "Templates", "Could not save the template. Choose a writable folder.")
