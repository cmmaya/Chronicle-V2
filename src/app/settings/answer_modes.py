"""Settings > Companion answer modes card, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from .. import theme
from dataclasses import replace
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QLineEdit, QPlainTextEdit,
)
from ... import config
from .common import (
    MUTED, GOLD, CREAM, _label, _centered_button, _SettingCard,
)
import logging
logger = logging.getLogger("src.app.settings_dialog")


class _AnswerModesCard(_SettingCard):
    """BU228: Settings > AI > Answer modes. Add, edit, duplicate, delete,
    drag to reorder, pick the auto-answer mode and try a mode out."""

    def __init__(self, window, *, draft=None):
        self._draft = draft if draft is not None else window
        super().__init__("Answer modes",
                         "The assistants in the answer box's list, in the main window and the "
                         "companion. Edit their instructions, add your own, delete or drag to reorder.")
        from PySide6.QtWidgets import QListWidget

        from ...assistant import answer_modes as am
        self._am = am
        self._window = window
        self._try_thread = None
        prefs = self._draft._read_preferences()
        self.modes = am.load_modes(prefs)
        self.default_id = am.default_mode_id(prefs)
        self.auto_id = am.auto_mode_id(prefs)

        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setFixedHeight(130)
        self.list.setToolTip("Drag a mode to change its place in the answer box's list.")
        self.list.model().rowsMoved.connect(self._on_reordered)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.body.addWidget(self.list)

        buttons = QHBoxLayout()
        buttons.setSpacing(theme.px('sm', 6))
        self.add_button = _centered_button("Add", 70)
        self.duplicate_button = _centered_button("Duplicate", 110)
        self.delete_button = _centered_button("Delete", 90)
        self.reset_button = _centered_button("Reset", 80)
        self.reset_button.setToolTip("Put a built-in assistant back to how it shipped.")
        self.auto_button = _centered_button("Use for auto-answers", 175)
        self.auto_button.setToolTip("Questions heard in the meeting are answered with this mode.")
        for button, slot in ((self.add_button, self.add_mode), (self.duplicate_button, self.duplicate_mode),
                             (self.delete_button, self.delete_mode), (self.reset_button, self.reset_mode)):
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.body.addLayout(buttons)
        self.auto_button.clicked.connect(self.use_for_auto)
        self.body.addWidget(self.auto_button, alignment=Qt.AlignLeft)

        self.body.addWidget(_label("Name - shown in the answer box's list, keep it short", MUTED, 9.5))
        self.name_input = QLineEdit()
        self.name_input.setMaxLength(am.MAX_NAME)
        self.body.addWidget(self.name_input)
        self.body.addWidget(_label("Instructions - how to answer, in your own words", MUTED, 9.5))
        self.instructions_input = QPlainTextEdit()
        self.instructions_input.setFixedHeight(140)
        self.body.addWidget(self.instructions_input)
        self.body.addWidget(_label("Sources - what the answer may use", MUTED, 9.5))
        self.source_boxes = {}
        for key in am.SOURCES:
            box = QCheckBox(am.SOURCE_LABELS[key].replace("&", "&&"))
            self.source_boxes[key] = box
            self.body.addWidget(box)
        self.body.addWidget(_label("Model - for this mode only; another choice overrides the "
                                   "default model for its answers", MUTED, 9.5, wrap=True))
        row = QHBoxLayout()
        from ..settings_dialog import SettingsDialog  # BU273: avoids a circular import
        self.model_combo = SettingsDialog._combo(240)
        self.model_combo.setToolTip("Leave on the default model unless this mode needs another.")
        self.model_combo.addItem("Default model", None)
        row.addWidget(self.model_combo)
        row.addStretch(1)
        self.body.addLayout(row)
        self.save_button = _centered_button("Save mode" if draft is None else "Apply to draft", 140)
        self.save_button.clicked.connect(self.save_current)
        self.status_label = _label("", GOLD, 10, wrap=True)
        row = QHBoxLayout()
        row.addWidget(self.save_button)
        row.addWidget(self.status_label, 1)
        self.body.addLayout(row)

        self.body.addWidget(_label("Try it - asks about your last session", MUTED, 9.5))
        row = QHBoxLayout()
        self.try_input = QLineEdit()
        self.try_input.setPlaceholderText("e.g. What were the main points?")
        self.try_button = _centered_button("Try it", 90)
        self.try_button.clicked.connect(self.try_mode)
        row.addWidget(self.try_input, 1)
        row.addWidget(self.try_button)
        self.body.addLayout(row)
        self.try_result = _label("", CREAM, 10, wrap=True)
        self.try_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body.addWidget(self.try_result)
        self._fill_list(0)

    # -- list ---------------------------------------------------------------

    def _fill_list(self, row: int) -> None:
        from PySide6.QtWidgets import QListWidgetItem
        with QSignalBlocker(self.list):
            self.list.clear()
            for mode in self.modes:
                text = mode.name + ("   (auto-answers)" if mode.id == self.auto_id else "")
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, mode.id)
                item.setToolTip(mode.tooltip)
                self.list.addItem(item)
            self.list.setCurrentRow(max(0, min(row, len(self.modes) - 1)))
        self._show_current()

    def set_model_choices(self, models, allowed: bool) -> None:
        """The AI page's service decides the list. A single-vendor key (OpenAI,
        Anthropic) keeps every mode on the AI page's model."""
        self.model_combo.setEnabled(allowed)
        self.model_combo.setToolTip(
            "Leave on the default model unless this mode needs another." if allowed
            else "This AI service uses the default model for every answer.")
        with QSignalBlocker(self.model_combo):
            self.model_combo.clear()
            self.model_combo.addItem("Default model", None)
            if allowed:
                for model in models:
                    model_id = model.get("id") if isinstance(model, dict) else model
                    self.model_combo.addItem(str(model_id), model_id)
            mode = self.current()
            saved = mode.model if mode is not None and allowed else None
            index = self.model_combo.findData(saved) if saved else 0
            if index < 0:
                self.model_combo.addItem(saved, saved)
                index = self.model_combo.count() - 1
            self.model_combo.setCurrentIndex(index)

    def current(self):
        row = self.list.currentRow()
        return self.modes[row] if 0 <= row < len(self.modes) else None

    def _on_current_changed(self, item, previous):
        if self._draft is not self._window and previous is not None and item is not None:
            previous_id = previous.data(Qt.UserRole)
            row = next((i for i, mode in enumerate(self.modes) if mode.id == previous_id), None)
            if row is not None and self._fields_changed(self.modes[row]):
                if not self._save_fields(row):
                    with QSignalBlocker(self.list):
                        self.list.setCurrentItem(previous)
                    return
                mode = self.modes[row]
                previous.setText(mode.name + ("   (auto-answers)" if mode.id == self.auto_id else ""))
                previous.setToolTip(mode.tooltip)
        self._show_current()

    def _show_current(self, _row=None) -> None:
        mode = self.current()
        if mode is None:
            return
        self.name_input.setText(mode.name)
        self.instructions_input.setPlainText(mode.instructions)
        for key, box in self.source_boxes.items():
            box.setChecked(key in mode.sources)
        index = self.model_combo.findData(mode.model) if mode.model else 0
        if index < 0 and self.model_combo.isEnabled():
            self.model_combo.addItem(mode.model, mode.model)
            index = self.model_combo.count() - 1
        self.model_combo.setCurrentIndex(max(0, index))
        self.reset_button.setEnabled(self._am.builtin(mode.id) is not None)
        self.delete_button.setEnabled(self._am.can_delete(self.modes))

    def _on_reordered(self, *_args) -> None:
        order = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        by_id = {m.id: m for m in self.modes}
        self.modes = [by_id[i] for i in order if i in by_id]
        self._persist("Order saved.")

    def move(self, row: int, to: int) -> None:
        """Move a mode (what drag-and-drop does)."""
        self.modes.insert(to, self.modes.pop(row))
        self._persist("Order saved.")
        self._fill_list(to)

    # -- actions ------------------------------------------------------------

    def _persist(self, message: str) -> bool:
        try:
            values = self._am.save_values(self.modes, self.default_id, self.auto_id)
        except ValueError as e:
            self.status_label.setText(str(e))
            return False
        self.default_id, self.auto_id = values[self._am.DEFAULT_PREF], values[self._am.AUTO_PREF]
        self._draft._update_preferences(values)
        reload = getattr(self._window, "_reload_answer_mode_chips", None)
        if reload is not None and self._draft is self._window:
            reload()
        self.status_label.setText(message)
        return True

    def add_mode(self) -> None:
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        mode = self._am.AnswerMode(self._am.new_id("New mode", {m.id for m in self.modes}),
                                   "New mode", "Answer the question clearly.")
        self.modes.append(mode)
        self._persist("Added. Enter a name and instructions.")
        self._fill_list(len(self.modes) - 1)

    def duplicate_mode(self) -> None:
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        source = self.current()
        if source is None:
            return
        copy = self._am.AnswerMode(**dict(source.to_dict(), builtin=False))
        copy.name = (source.name + " copy")[: self._am.MAX_NAME]
        copy.id = self._am.new_id(copy.name, {m.id for m in self.modes})
        row = self.list.currentRow() + 1
        self.modes.insert(row, copy)
        self._persist("Duplicated.")
        self._fill_list(row)

    def delete_mode(self) -> None:
        mode = self.current()
        if mode is None:
            return
        if not self._am.can_delete(self.modes):
            self.status_label.setText("Keep at least one answer mode.")
            return
        row = self.list.currentRow()
        self.modes.pop(row)
        self._persist(f'Deleted "{mode.name}".')
        self._fill_list(row)

    def reset_mode(self) -> None:
        mode = self.current()
        preset = self._am.builtin(mode.id) if mode else None
        if preset is None:
            return
        row = self.list.currentRow()
        self.modes[row] = preset
        self._persist("Back to default.")
        self._fill_list(row)

    def use_for_auto(self) -> None:
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        mode = self.current()
        if mode is None:
            return
        self.auto_id = mode.id
        row = self.list.currentRow()
        self._persist(f'Auto-answers now use "{mode.name}".')
        self._fill_list(row)

    def has_unsaved_fields(self):
        mode = self.current()
        return mode is not None and self._fields_changed(mode)

    def _fields_changed(self, mode):
        return (
            self.name_input.text().strip() != mode.name
            or self.instructions_input.toPlainText().strip() != mode.instructions
            or [key for key, box in self.source_boxes.items() if box.isChecked()] !=
            [key for key in self.source_boxes if key in mode.sources]
            or (self.model_combo.isEnabled() and self.model_combo.currentData() != mode.model)
        )

    def save_current(self) -> bool:
        row = self.list.currentRow()
        if self.current() is None or not self._save_fields(row):
            return False
        self._fill_list(row)
        return True

    def _save_fields(self, row) -> bool:
        mode = self.modes[row]
        name = self.name_input.text().strip()
        if not name:
            self.status_label.setText("Give the mode a name; it is shown in the answer box's list.")
            return False
        sources = [k for k in self._am.SOURCES if self.source_boxes[k].isChecked()]
        if not sources:
            self.status_label.setText("Pick at least one source.")
            return False
        model = self.model_combo.currentData() if self.model_combo.isEnabled() else mode.model
        self.modes[row] = replace(mode, name=name, sources=sources, model=model,
                                  instructions=self.instructions_input.toPlainText().strip())
        if not self._persist("Saved." if self._draft is self._window else "Ready to save with Settings."):
            self.modes[row] = mode
            return False
        return True

    def try_mode(self) -> None:
        """Ask a sample question about the last session, in the background."""
        question = self.try_input.text().strip()
        if (self._draft is not self._window and self._draft.changes.keys() &
                {"ai_provider", "ai_base_urls", "ai_models", "ai_task_models", "selected_model"}):
            self.try_result.setText("Save Settings before trying a mode with the new AI connection.")
            return
        if self._draft is not self._window and self.has_unsaved_fields() and not self.save_current():
            return
        mode = self.current()
        service = getattr(self._window, "assistant_service", None)
        if not question or mode is None:
            self.try_result.setText("Type a question to try this mode.")
            return
        if service is None:
            self.try_result.setText("The assistant isn't ready. Check the AI service above first.")
            return
        session_id = None
        try:
            sessions = self._window.session_manager.db.list_sessions()
            session_id = sessions[0]["id"] if sessions else None
        except Exception:  # noqa: BLE001 - general knowledge still works
            logger.debug("No session for Try it", exc_info=True)
        from ..window import AssistantQueryThread
        kwargs = self._am.build_instructions(mode)
        thread = AssistantQueryThread(
            assistant_service=service, question=question,
            agent_id=config.ASSISTANT_AGENTS.get("default"), explicit_scope="current_session",
            active_session_id=session_id, selected_session_id=session_id, conversation_id=None,
            persist=False, task="assistant", **kwargs)
        thread.finished_signal.connect(lambda r: self.try_result.setText(
            getattr(r, "answer", None) or getattr(r, "error", None) or "No answer."))
        thread.error_signal.connect(lambda _m: self.try_result.setText(
            "The answer could not be made. Check your AI connection on this page."))
        self.try_result.setText("Thinking...")
        self._try_thread = thread
        thread.start()
