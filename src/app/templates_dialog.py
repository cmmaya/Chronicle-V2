"""Settings controls and editor for session summary templates."""

from . import theme
from .theme import PALETTE as _C
import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QToolButton, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from ..rag.indexer import index_session_content
from ..summarization.templates import (
    GUIDANCE_MAX_CHARS, GUIDANCE_MAX_WORDS, INSTRUCTION_MAX_CHARS, INSTRUCTION_MAX_WORDS, MAX_SECTIONS,
    SECTION_TITLE_MAX_CHARS, SECTION_TITLE_MAX_WORDS, TEMPLATE_NAME_MAX_CHARS, TEMPLATE_NAME_MAX_WORDS,
    SOURCES, Section, builtin_sections, export_template, generate_template_summary, import_template, load_sections,
    template_problems, validate_template,
)
from .session_manager import SessionManager
from .workspace.modal import WorkspaceModal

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
        """Regenerate (BU234). Never describes screenshots: sections that ask
        for screenshots use the descriptions already stored (BU238)."""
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


# One line on what each of Chronicle's own sections does (BU232 reuse menu).
BUILTIN_SECTION_HELP = {
    "overview": "One short paragraph on the main topic.",
    "key_points": "3–7 distinct points from the session.",
    "due_dates": "Every stated deadline; becomes calendar cards you can click.",
    "decisions": "Only decisions that were clearly stated.",
    "open_questions": "Questions and unclear points the speakers raised.",
}


def _limited(edit, limit):
    """Stop ``edit`` accepting text past ``limit`` characters without cutting
    text that is already longer (templates from before the limits)."""
    edit.setMaxLength(max(limit, len(edit.text())))
    edit.textChanged.connect(lambda text: edit.setMaxLength(max(limit, len(text))))


def _word_counter(text, limit):
    words = len(text.split())
    color = _C.RED_350 if words > limit else _C.BLUE_300
    return f'<span style="color:{color};">{words}/{limit} words</span>'


class SectionRow(QWidget):
    """One section of a template: title | instruction | ↑ ↓ ✕."""

    changed = Signal()
    move_requested = Signal(object, int)
    remove_requested = Signal(object)
    enter_pressed = Signal(object)

    def __init__(self, section, readonly=False, parent=None):
        super().__init__(parent)
        self.kind = section.kind
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 4)
        outer.setSpacing(theme.px('xs', 2))
        layout = QHBoxLayout()
        outer.addLayout(layout)
        self.title = QLineEdit(section.title)
        self.title.setPlaceholderText("Section title")
        self.title.setToolTip(f"Up to {SECTION_TITLE_MAX_WORDS} words.")
        _limited(self.title, SECTION_TITLE_MAX_CHARS)
        self.title.setReadOnly(readonly)
        self.title.textChanged.connect(self.changed)
        layout.addWidget(self.title, 2)
        self.instruction = None
        self.counter = None
        if section.builtin:
            badge = QLabel("📅" if section.kind == "due_dates" else "★")
            badge.setToolTip("One of Chronicle's own sections. You can rename it; its rules stay.")
            layout.addWidget(badge)
            rules = QLabel(f"Chronicle's rules: {BUILTIN_SECTION_HELP[section.kind]}")
            rules.setWordWrap(True)
            rules.setStyleSheet(f"QLabel {{ color: {_C.BLUE_300}; }}")
            layout.addWidget(rules, 4)
        else:
            self.instruction = QLineEdit(section.instruction)
            self.instruction.setPlaceholderText("What should this section say?")
            self.instruction.setToolTip(f"Up to {INSTRUCTION_MAX_WORDS} words.")
            _limited(self.instruction, INSTRUCTION_MAX_CHARS)
            self.instruction.setReadOnly(readonly)
            self.instruction.textChanged.connect(self.changed)
            self.instruction.textChanged.connect(self._count)
            self.instruction.returnPressed.connect(lambda: self.enter_pressed.emit(self))
            self.counter = QLabel()
            self.counter.setTextFormat(Qt.RichText)
            layout.addWidget(self.instruction, 4)
            layout.addWidget(self.counter)
            self._count()
        self.up = QToolButton(text="↑", toolTip="Move up (Alt+↑)")
        self.down = QToolButton(text="↓", toolTip="Move down (Alt+↓)")
        self.remove = QToolButton(text="✕", toolTip="Remove this section")
        self.up.clicked.connect(lambda: self.move_requested.emit(self, -1))
        self.down.clicked.connect(lambda: self.move_requested.emit(self, 1))
        self.remove.clicked.connect(lambda: self.remove_requested.emit(self))
        for button in (self.up, self.down, self.remove):
            button.setFocusPolicy(Qt.NoFocus)  # Tab goes title -> instruction -> next row
            button.setEnabled(not readonly)
            layout.addWidget(button)
        # What this section draws on (BU238).
        sources_row = QHBoxLayout()
        sources_row.addWidget(QLabel("Uses:"))
        self.sources = {}
        for source, label, _name in SOURCES:
            box = QCheckBox(label)
            box.setChecked(source in section.sources)
            box.setEnabled(not readonly)
            box.setToolTip(f"Let this section use {_name}.")
            box.toggled.connect(self.changed)
            sources_row.addWidget(box)
            self.sources[source] = box
        sources_row.addStretch(1)
        outer.addLayout(sources_row)
        if not readonly:
            for key, step in (("Alt+Up", -1), ("Alt+Down", 1)):
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.setContext(Qt.WidgetWithChildrenShortcut)
                shortcut.activated.connect(lambda step=step: self.move_requested.emit(self, step))

    def _count(self):
        self.counter.setText(_word_counter(self.instruction.text(), INSTRUCTION_MAX_WORDS))

    def section(self):
        instruction = self.instruction.text().strip() if self.instruction else ""
        sources = tuple(source for source, box in self.sources.items() if box.isChecked())
        return Section(self.title.text().strip(), instruction, self.kind, sources)

    def is_empty(self):
        return self.instruction is not None and not self.title.text().strip() and not self.instruction.text().strip()


class TemplateEditor(WorkspaceModal):
    """New / Edit template: a name, then one row per section (BU232)."""

    def __init__(self, window, record, parent):
        super().__init__(parent, (780, 650))
        self.window = window
        self.db = window.session_manager.db
        self.record = record
        self.saved_id = None
        self.rows = []
        self.readonly = bool(record.get("builtin"))
        self.setWindowTitle("Built-in template" if self.readonly
                            else "Edit template" if record.get("id") else "New template")
        layout = QVBoxLayout(self.surface)
        layout.setContentsMargins(16, theme.px('md', 14), 16, theme.px('md', 14))
        self.heading = QLabel(self.windowTitle())
        self.heading.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(self.heading)

        top = QHBoxLayout()
        self.name = QLineEdit(record.get("name", ""))
        self.name.setAccessibleName("Template name")
        self.name.setPlaceholderText("Weekly standup")
        self.name.setToolTip(f"Up to {TEMPLATE_NAME_MAX_WORDS} words.")
        _limited(self.name, TEMPLATE_NAME_MAX_CHARS)
        self.icon = QLineEdit(record.get("icon", ""))
        self.icon.setAccessibleName("Template icon")
        self.icon.setPlaceholderText("Icon")
        self.icon.setToolTip("Optional emoji or symbol shown before the name.")
        self.icon.setMaxLength(max(4, len(self.icon.text())))
        self.icon.setFixedWidth(64)
        name_label = QLabel("&Name")
        name_label.setBuddy(self.name)
        top.addWidget(name_label)
        top.addWidget(self.name, 1)
        top.addWidget(self.icon)
        layout.addLayout(top)

        header = QLabel("Each row is one section of the summary: a title and what it should say.")
        header.setWordWrap(True)
        layout.addWidget(header)
        rows_widget = QWidget()
        self.rows_layout = QVBoxLayout(rows_widget)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(rows_widget)
        layout.addWidget(scroll, 1)

        add_row = QHBoxLayout()
        add_row.addStretch(1)
        self.add_button = QToolButton(text="Add section")
        self.add_button.setMinimumWidth(114)
        self.add_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.add_button.setPopupMode(QToolButton.MenuButtonPopup)
        self.add_button.setToolTip("Add a section. The arrow reuses one of Chronicle's sections "
                                   "or a section from your other templates.")
        self.add_button.clicked.connect(lambda: self.add_row())
        self.reuse_menu = QMenu("Reuse a section", self)
        self.reuse_menu.aboutToShow.connect(self._fill_reuse_menu)
        self.add_button.setMenu(self.reuse_menu)
        add_row.addWidget(self.add_button)
        layout.addLayout(add_row)

        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(f"QLabel {{ color: {_C.RED_350}; }}")
        layout.addWidget(self.problem)

        guidance_label = QLabel("Extra &guidance (optional), applied to the whole summary:")
        # A built-in's stored instructions are its whole prompt, not guidance.
        self.guidance = QPlainTextEdit("" if self.readonly else record.get("instructions", ""))
        self.guidance.setPlaceholderText("For example: Keep it short and use plain words.")
        self.guidance.setFixedHeight(64)
        self.guidance.textChanged.connect(self._refresh)
        guidance_label.setBuddy(self.guidance)
        self.guidance_counter = QLabel()
        self.guidance_counter.setTextFormat(Qt.RichText)
        guidance_row = QHBoxLayout()
        guidance_row.addWidget(guidance_label, 1)
        guidance_row.addWidget(self.guidance_counter)
        layout.addLayout(guidance_row)
        layout.addWidget(self.guidance)

        preview_note = QLabel("Try on a session sends that session's transcript to the AI service "
                              "chosen in Settings → AI.")
        preview_note.setWordWrap(True)
        layout.addWidget(preview_note)
        bottom = QHBoxLayout()
        self.try_button = QPushButton("Try on a session")
        self.try_button.clicked.connect(self.preview)
        bottom.addWidget(self.try_button)
        bottom.addStretch(1)
        self.buttons = QDialogButtonBox()
        self.duplicate_button = self.buttons.addButton("Duplicate to edit", QDialogButtonBox.ActionRole)
        self.duplicate_button.clicked.connect(self.duplicate)
        self.cancel_button = self.buttons.addButton("Close", QDialogButtonBox.RejectRole)
        self.save_button = self.buttons.addButton(QDialogButtonBox.Save)
        self.save_button.clicked.connect(self.save)
        self.cancel_button.clicked.connect(self.reject)
        bottom.addWidget(self.buttons)
        layout.addLayout(bottom)

        self.name.textChanged.connect(self._refresh)
        self._load(record)
        self._original = self._draft()

    def has_unsaved_changes(self):
        return not self.readonly and self._draft() != self._original

    # -- rows -----------------------------------------------------------------

    def _load(self, record):
        for row in list(self.rows):
            self._drop(row)
        sections = load_sections(record["sections"]) if record.get("sections") else [Section("")]
        for section in sections:
            self.add_row(section, focus=False)
        for field in (self.name, self.icon):
            field.setReadOnly(self.readonly)
        self.guidance.setReadOnly(self.readonly)
        self.duplicate_button.setVisible(self.readonly)
        self.save_button.setVisible(not self.readonly)
        self._refresh()

    def add_row(self, section=None, focus=True):
        if len(self.rows) >= MAX_SECTIONS:
            return None
        row = SectionRow(section or Section(""), self.readonly)
        row.changed.connect(self._refresh)
        row.move_requested.connect(self.move_row)
        row.remove_requested.connect(self.remove_row)
        row.enter_pressed.connect(self._enter_in_row)
        self.rows.append(row)
        self.rows_layout.insertWidget(len(self.rows) - 1, row)
        self._relayout()
        if focus:
            row.title.setFocus()
        return row

    def _enter_in_row(self, row):
        if row is self.rows[-1]:
            self.add_row()

    def move_row(self, row, step):
        index = self.rows.index(row)
        target = index + step
        if not 0 <= target < len(self.rows):
            return
        self.rows.insert(target, self.rows.pop(index))
        self.rows_layout.removeWidget(row)
        self.rows_layout.insertWidget(target, row)
        self._relayout()
        (row.instruction if row.instruction and row.instruction.hasFocus() else row.title).setFocus()

    def remove_row(self, row):
        self._drop(row)
        self._relayout()

    def _drop(self, row):
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.hide()
        row.deleteLater()

    def _relayout(self):
        previous = self.name
        for index, row in enumerate(self.rows):
            row.up.setEnabled(not self.readonly and index > 0)
            row.down.setEnabled(not self.readonly and index < len(self.rows) - 1)
            for field in (row.title, row.instruction):
                if field is not None:
                    QWidget.setTabOrder(previous, field)
                    previous = field
        QWidget.setTabOrder(previous, self.guidance)
        self._refresh()

    def _fill_reuse_menu(self):
        self.reuse_menu.clear()
        self.reuse_menu.addSection("Chronicle sections")
        self.reuse_menu.setToolTipsVisible(True)
        for section in builtin_sections():
            action = self.reuse_menu.addAction(section.title)
            action.setToolTip(BUILTIN_SECTION_HELP[section.kind])
            action.triggered.connect(lambda _=False, section=section: self.add_row(section))
        others = [record for record in self.db.list_templates()
                  if not record["builtin"] and record["id"] != self.record.get("id")]
        if others:
            self.reuse_menu.addSection("From your templates")
        for record in others:
            submenu = self.reuse_menu.addMenu(f"{record['icon']} {record['name']}".strip())
            for section in load_sections(record["sections"]):
                action = submenu.addAction(section.title)
                action.triggered.connect(lambda _=False, section=section: self.add_row(section))

    # -- state ----------------------------------------------------------------

    def sections(self):
        return [row.section() for row in self.rows if not row.is_empty()]

    def _draft(self):
        return {
            "name": self.name.text(), "icon": self.icon.text(),
            "instructions": self.guidance.toPlainText(), "sections": self.sections(),
            "example_output": self.record.get("example_output", ""),
        }

    def _refresh(self):
        guidance = self.guidance.toPlainText()
        over = len(guidance.split()) > GUIDANCE_MAX_WORDS or len(guidance) > GUIDANCE_MAX_CHARS
        self.guidance_counter.setText(("Shorten this to save · " if over else "")
                                      + _word_counter(guidance, GUIDANCE_MAX_WORDS))
        self.add_button.setEnabled(not self.readonly and len(self.rows) < MAX_SECTIONS)
        if self.readonly:
            self.problem.setText("Built-in templates can't be changed. Click Duplicate to edit a copy.")
            return
        problems = template_problems(self._draft())
        self.problem.setText(problems[0] if problems else "")
        self.save_button.setEnabled(not problems)

    def values(self):
        return validate_template(self._draft())

    def duplicate(self):
        self.record = {**self.record, "id": None, "builtin": None, "instructions": "",
                       "name": f"{self.record['name']} copy"}
        self.readonly = False
        self.name.setText(self.record["name"])
        self.setWindowTitle("New template")
        self.heading.setText(self.windowTitle())
        self._load(self.record)
        self.name.setFocus()
        self.name.selectAll()

    def save(self):
        try:
            self.saved_id = self.db.save_template(self.values(), self.record.get("id"))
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
    """Settings → Summary (BU233): the auto-summary and describe-screenshots
    switches (at the top, BU238), default template, folder defaults and the
    template list."""

    def __init__(self, window, *, draft=None):
        super().__init__()
        from .settings_dialog import PixelToggle, _SettingCard

        self.window = window
        self.db = window.session_manager.db
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px('sm', 10))

        self.auto_summary = None
        action = getattr(window, "auto_summary_action", None)
        if action is not None:
            def set_auto_summary(value):
                if draft is not None:
                    draft._set_preference("auto_summary_after_stop", value)
                elif action.isChecked() != value:
                    action.trigger()  # the window saves the preference

            initial = (action.isChecked() if draft is None else
                       draft._get_preference("auto_summary_after_stop", action.isChecked()))
            self.auto_summary = PixelToggle(initial)
            self.auto_summary.toggled.connect(set_auto_summary)
            if draft is None:
                action.toggled.connect(self.auto_summary.setChecked)
            layout.addWidget(_SettingCard("Summarize after a session ends",
                                          "Make a summary as soon as transcription finishes.",
                                          self.auto_summary))

        # Shown whenever the page is: the real window has both preference
        # helpers; a window without them gets the default and no saving.
        preferences = draft if draft is not None else window
        get_preference = getattr(preferences, "_get_preference", lambda key, default=None: default)
        set_preference = getattr(preferences, "_set_preference", None)
        from .. import config
        from ..screenshots.context_generator import (
            DESCRIBE_BEFORE_SUMMARY, ai_service_is_local, describe_before_summary,
        )

        self.describe_screenshots = PixelToggle(
            describe_before_summary(get_preference(DESCRIBE_BEFORE_SUMMARY, None)))
        if set_preference is not None:
            self.describe_screenshots.toggled.connect(
                lambda value: set_preference(DESCRIBE_BEFORE_SUMMARY, bool(value)))
        else:
            self.describe_screenshots.setEnabled(False)
        service = config.AI_PROVIDERS[config.get_ai_provider()]["label"]
        where = ("Your AI service runs on this computer, so nothing leaves it." if ai_service_is_local()
                 else f"Screenshots go to {service} over the internet.")
        layout.addWidget(_SettingCard(
            "Describe screenshots before the summary",
            "When a session ends, sends each screenshot to your AI service for summary sections "
            "that use Screenshots. A cloud AI service receives these images over the internet."
            if draft is not None else
            f"Send screenshots to your AI service for summary sections that use Screenshots. {where}",
            self.describe_screenshots, essential=True))

        self.global_default = QComboBox()
        self.global_default.setToolTip("Used for new summaries unless the session's folder has its own.")
        card = _SettingCard("Default template",
                            "Used for new summaries unless the session's folder has its own.",
                            self.global_default)
        default_card = card
        layout.addWidget(card)

        self.folder = QComboBox()
        self.folder.setToolTip("Choose the folder whose default template you want to change.")
        self.folder_default = QComboBox()
        self.folder_default.setToolTip("Use this template for summaries of sessions in the selected folder.")
        card = _SettingCard("Folder defaults",
                            "A folder can use its own template, for example one for each course.")
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(self.folder_default, 1)
        card.body.addLayout(folder_row)
        folder_card = card
        layout.addWidget(card)

        card = _SettingCard("Templates", "What each summary contains, as a list of sections. "
                                         "Double-click a template to edit it.")
        self.library = QListWidget()
        self.library.setMinimumHeight(150)
        self.library.itemDoubleClicked.connect(lambda _item: self.edit())
        card.body.addWidget(self.library)
        actions = QHBoxLayout()
        files = QHBoxLayout()  # second row, so the page fits the dialog's width
        self.buttons = {}
        for label, handler, tip in (
            ("Create template", self.new, "Make a new template from sections."),
            ("Edit", self.edit, "Edit the selected template. Built-in templates open read-only."),
            ("Duplicate", self.duplicate, "Make an editable copy of the selected template."),
            ("Delete", self.delete, "Delete the selected template. Saved summaries are kept."),
            ("Import…", self.import_file, "Add a template from a JSON file."),
            ("Export…", self.export_file, "Save the selected template as a JSON file to share."),
        ):
            button = QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(handler)
            (files if label.endswith("…") or label == "Delete" else actions).addWidget(button)
            self.buttons[label] = button
        actions.addStretch(1)
        files.addStretch(1)
        self.delete_button = self.buttons["Delete"]
        card.body.addLayout(actions)
        card.body.addLayout(files)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.hide()
        card.body.addWidget(self.notice)
        layout.addWidget(card)

        self.refresh()
        self.library.currentRowChanged.connect(lambda _row: self.update_actions())
        self.folder.currentIndexChanged.connect(self.refresh_folder_default)
        if draft is None:
            self.global_default.activated.connect(lambda: self.save_default())
            self.folder_default.activated.connect(lambda: self.save_default(self.folder.currentData()))
        else:
            set_global = QPushButton("Set default now")
            set_global.clicked.connect(lambda: self.save_default())
            default_card.body.addWidget(set_global, alignment=Qt.AlignRight)
            set_folder = QPushButton("Set folder default now")
            set_folder.clicked.connect(lambda: self.save_default(self.folder.currentData()))
            set_folder.setEnabled(self.folder.currentData() is not None)
            self.folder.currentIndexChanged.connect(
                lambda: set_folder.setEnabled(self.folder.currentData() is not None))
            folder_card.body.addWidget(set_folder, alignment=Qt.AlignRight)

    def refresh(self, selected=None):
        if selected is None:
            selected = self.selected_id()
        self.templates = self.db.list_templates()
        self.library.clear()
        for record in self.templates:
            count = len(record["sections"])
            text = f"{record['icon']} {record['name']}".strip()
            text += f"   ·   {count} section{'s' if count != 1 else ''}"
            if record["builtin"]:
                text += "   ·   Built-in"
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, record["id"])
            self.library.addItem(item)
            if record["id"] == selected:
                self.library.setCurrentItem(item)
        if self.library.currentRow() < 0 and self.library.count():
            self.library.setCurrentRow(0)
        default_id = self.db.get_default_template_id()
        if default_id is None:
            default_id = next((r["id"] for r in self.templates if r["builtin"] == "full"), None)
        fill_template_combo(self.global_default, self.templates, default_id)
        folder_id = self.folder.currentData()
        self.folder.blockSignals(True)
        self.folder.clear()
        for folder in self.db.list_folders():
            self.folder.addItem(folder["name"], folder["id"])
        if not self.folder.count():
            self.folder.addItem("No folders yet", None)
        self.folder.setCurrentIndex(max(0, self.folder.findData(folder_id)))
        self.folder.blockSignals(False)
        self.refresh_folder_default()
        self.update_actions()

    def refresh_folder_default(self):
        folder_id = self.folder.currentData()
        folder = self.db.get_folder(folder_id) if folder_id is not None else None
        fill_template_combo(self.folder_default, self.templates,
                            folder["default_template_id"] if folder else None,
                            "Use default template")
        self.folder_default.setEnabled(folder is not None)
        self.folder.setEnabled(folder is not None)

    def save_default(self, folder_id=None):
        combo = self.global_default if folder_id is None else self.folder_default
        try:
            self.db.set_default_template(combo.currentData(), folder_id)
            self.show_notice("Default template updated.")
        except Exception as error:
            show_template_error(self, error)
            self.refresh()

    def selected_id(self):
        item = self.library.currentItem()
        return item.data(Qt.UserRole) if item is not None else None

    def selected(self):
        template_id = self.selected_id()
        return self.db.get_template(template_id) if template_id is not None else None

    def update_actions(self):
        record = self.selected()
        for label in ("Edit", "Duplicate", "Export…"):
            self.buttons[label].setEnabled(record is not None)
        self.delete_button.setEnabled(bool(record and not record["builtin"]))

    def show_notice(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def open_editor(self, record):
        editor = TemplateEditor(self.window, record, self)
        if editor.exec():
            self.refresh(editor.saved_id)
        editor.deleteLater()

    def new(self):
        self.show_notice("")
        self.open_editor({})

    def edit(self):
        record = self.selected()
        if record:
            self.show_notice("")
            self.open_editor(record)

    def duplicate(self):
        record = self.selected()
        if record:
            self.show_notice("")
            self.open_editor({**record, "id": None, "builtin": None,
                              "instructions": "" if record["builtin"] else record["instructions"],
                              "name": f"{record['name']} copy"})

    def delete(self):
        record = self.selected()
        if not record or record["builtin"]:
            return
        if QMessageBox.question(
            self, "Delete template", f"Delete {record['name']}? Saved summaries will be kept.",
        ) != QMessageBox.Yes:
            return
        uses = ["the default template"] if self.db.get_default_template_id() == record["id"] else []
        uses += [f"the {folder['name']} folder" for folder in self.db.list_folders()
                 if folder.get("default_template_id") == record["id"]]
        try:
            self.db.delete_template(record["id"])
        except Exception as error:
            show_template_error(self, error)
            return
        self.refresh()
        self.show_notice(f"{record['name']} was deleted. It was used by {' and '.join(uses)}; "
                         "those now use Chronicle default." if uses else f"{record['name']} was deleted.")

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import template", "", "Template JSON (*.json)")
        if path:
            try:
                self.refresh(self.db.save_template(import_template(Path(path))))
            except ValueError as error:
                QMessageBox.warning(self, "Templates", f"Could not import the template. {error}")
            except OSError:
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
