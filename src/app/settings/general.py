"""Settings > General and Library page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QPushButton,
)
from ...export import exporter
from ...transcription.engines import LANGUAGES
from .common import (
    CREAM, PixelToggle, _label, _SettingCard,
)
from .transcription import interface_text, fill_language_combo


class GeneralPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_general(self, layout) -> str:
        w = self._window
        for key, title, detail, default in (
            ("home_display_name", "Chat home name", "The name used in your home greeting. Leave empty for a neutral greeting.", ""),
            ("home_greeting", "Chat home greeting", "The greeting shown after Hi on your Chat home.", "how should we start exploring?"),
        ):
            field = QLineEdit(self.draft._get_preference(key, default))
            field.setAccessibleName(title)
            def save_greeting(_text, k=key, f=field):
                self.draft._set_preference(k, f.text().strip())

            field.textChanged.connect(save_greeting)
            layout.addWidget(_SettingCard(title, detail, field))
        self.logs_toggle = self._action_toggle(w.show_app_logs_action, "show_app_logs")
        layout.addWidget(_SettingCard(
            interface_text("Show log messages"),
            interface_text("Keep the one-line app log under the chat input."),
            self.logs_toggle))
        layout.addWidget(self._build_companion_card())  # BU223
        self._build_appearance(layout)
        motion = PixelToggle(bool(self.draft._get_preference("reduced_motion", False)))
        motion.setAccessibleName("Reduce motion")
        def apply_motion(enabled):
            self.draft._set_preference("reduced_motion", bool(enabled))
            for toggle in self.findChildren(PixelToggle):
                toggle._anim.setDuration(0 if enabled else 120)
        motion.toggled.connect(apply_motion)
        layout.addWidget(_SettingCard("Reduce motion",
            "Use immediate control changes and avoid temporary companion highlights.", motion))
        self._add_language_settings(layout)
        return interface_text("Personalise the interface and companion.")

    def _build_library(self, layout):
        layout.addWidget(self._build_export_card())
        layout.addWidget(self._build_action_items_card())
        return "Set defaults for finding, organising and exporting sessions."

    def _add_language_settings(self, layout):
        window = self._window
        output = QComboBox()
        fill_language_combo(output, "Same as the session")
        interface = QComboBox()
        for code in ("en", "es"):
            interface.addItem(interface_text(LANGUAGES[code]), code)

        controls = [
            (output, "output_language", None, "Write summaries and answers in",
             "Choose the language Chronicle uses for summaries and assistant answers."),
            (interface, "interface_language", "en", "Interface language",
             "Restart Chronicle to apply the interface language."),
        ]
        for control, key, default, title, detail in controls:
            control.setCurrentIndex(max(0, control.findData(self.draft._get_preference(key, default))))
            control.currentIndexChanged.connect(
                lambda _index, c=control, k=key: self.draft._set_preference(k, c.currentData()))
            control.setAccessibleName(interface_text(title))
            layout.addWidget(_SettingCard(interface_text(title), interface_text(detail), control))

    def _build_companion_card(self):
        """Controls for when and how the companion is shown."""
        from ..companion.window import SESSION_START_WINDOW_PREF, STARTUP_WINDOW_PREF

        window = self._window
        on_top = PixelToggle(bool(self.draft._get_preference("companion_on_top", False)))
        on_top.setAccessibleName("Keep the companion window on top")

        on_top.toggled.connect(lambda enabled: self.draft._set_preference("companion_on_top", enabled))
        card = _SettingCard(interface_text("Companion window"),
                            interface_text("The small window with notes, transcript and chat "
                                           "for the live session."))
        card.body.addWidget(_SettingCard(
            interface_text("Keep on top"),
            interface_text("Keep the companion above other windows, such as your call."),
            on_top))
        for key, title, detail, companion_label, main_label in (
            (SESSION_START_WINDOW_PREF, "When a session starts",
             "Choose which window is in front when recording begins.",
             "Show only the companion", "Keep the main window in front"),
        ):
            control = QComboBox()
            control.addItem(interface_text(companion_label), "companion")
            control.addItem(interface_text(main_label), "main")
            control.setCurrentIndex(max(0, control.findData(self.draft._get_preference(key))))
            control.currentIndexChanged.connect(
                lambda _index, c=control, k=key: self.draft._set_preference(k, c.currentData()))
            control.setAccessibleName(interface_text(title))
            card.body.addWidget(_SettingCard(interface_text(title), interface_text(detail), control))
        return card

    def _build_companion_auto_answer_card(self):
        """BU225: the companion answers questions it hears, on by default."""
        window = self._window
        toggle = PixelToggle(bool(self.draft._get_preference("companion_auto_answer", True)))
        toggle.setAccessibleName("Companion auto-answers")
        toggle.toggled.connect(lambda on: self.draft._set_preference("companion_auto_answer", bool(on)))
        card = _SettingCard("Companion auto-answers",
                            "Questions heard in a meeting are answered in the companion's Chat. "
                            "Each detected question uses AI credits.", toggle)
        # BU237: was only in the old transcripts window's menu.
        directed = PixelToggle(bool(self.draft._get_preference("live_qa_directed_only", False)))
        directed.setAccessibleName("Only questions aimed at me")
        directed.toggled.connect(
            lambda on: self.draft._set_preference("live_qa_directed_only", bool(on)))
        self.directed_only_toggle = directed
        card.body.addWidget(_SettingCard(
            "Only questions aimed at me",
            "Answer only questions addressed to you, not every question said in the meeting.",
            directed))
        return card

    def _build_action_items_card(self):
        """BU198: automatic extraction, "assigned to me" name and default due time."""
        window = self._window
        card = _SettingCard("Action items",
                            "Tasks, owners and due dates Chronicle finds in your sessions.")
        auto = PixelToggle(bool(self.draft._get_preference("action_items_auto", True)))
        auto.toggled.connect(lambda on: self.draft._set_preference("action_items_auto", on))
        card.body.addWidget(_SettingCard(
            "Find action items after each summary",
            "Uses your AI service once per summary. Off means only when you ask.", auto))
        card.body.addWidget(_label("Your name, for “Assigned to me”", CREAM, 10))
        name = QLineEdit(self.draft._get_preference("action_items_my_name", "")
                         or self.draft._get_preference("speaker_display_name", ""))
        name.setPlaceholderText("Same as your speaker name")
        name.textChanged.connect(
            lambda: self.draft._set_preference("action_items_my_name", name.text().strip()))
        card.body.addWidget(name)
        card.body.addWidget(_label("Time used when you send an item with a date to your calendar",
                                   CREAM, 10))
        times = QComboBox()
        for label, value in (("All day", "all_day"), ("9:00", "09:00"), ("12:00", "12:00"),
                             ("17:00", "17:00")):
            times.addItem(label, value)
        times.setCurrentIndex(max(0, times.findData(
            self.draft._get_preference("action_items_due_time", "17:00"))))
        times.currentIndexChanged.connect(
            lambda: self.draft._set_preference("action_items_due_time", times.currentData()))
        card.body.addWidget(times)
        return card

    def _build_export_card(self):
        window = self._window
        card = _SettingCard("Export defaults", "Start each session export with these choices.")

        formats = QComboBox()
        for key, label in exporter.FORMATS.items():
            formats.addItem(label, key)
        formats.setCurrentIndex(max(0, formats.findData(self.draft._get_preference("export_format", "md"))))
        formats.currentIndexChanged.connect(
            lambda: self.draft._set_preference("export_format", formats.currentData()))
        card.body.addWidget(_label("Default format", CREAM, 10))
        card.body.addWidget(formats)

        card.body.addWidget(_label("Sections selected when the export dialog opens", CREAM, 10))
        checks = {}
        defaults = self.draft._get_preference("export_sections", exporter.DEFAULT_SECTIONS)

        def save_sections():
            self.draft._set_preference("export_sections",
                                   [key for key, check in checks.items() if check.isChecked()])

        for key, label in exporter.SECTIONS.items():
            check = QCheckBox(label)
            check.setChecked(key in defaults)
            check.toggled.connect(save_sections)
            checks[key] = check
            card.body.addWidget(check)

        pattern = QLineEdit(self.draft._get_preference("export_pattern", exporter.DEFAULT_PATTERN))
        card.body.addWidget(_label("Filename pattern. Use {date}, {title} or {id}.", CREAM, 10))
        card.body.addWidget(pattern)

        pattern.setAccessibleName("Filename pattern")

        def validate_pattern():
            try:
                exporter.filename_stem(pattern.text(), "Session", "2000-01-01", 1)
            except ValueError as error:
                return str(error)
            return None

        pattern.textChanged.connect(lambda value: self.draft._set_preference("export_pattern", value))
        self._validators.append(("export_pattern", "Library", pattern, validate_pattern))

        card.body.addWidget(_label("Export folder. Leave blank to use Downloads.", CREAM, 10))
        row = QHBoxLayout()
        folder = QLineEdit(self.draft._get_preference("export_folder", ""))
        browse = QPushButton("Browse…")
        row.addWidget(folder, 1)
        row.addWidget(browse)
        card.body.addLayout(row)
        folder.textChanged.connect(
            lambda: self.draft._set_preference("export_folder", folder.text().strip()))

        def browse_folder():
            path = QFileDialog.getExistingDirectory(self, "Export Folder", folder.text())
            if path:
                folder.setText(path)
                self.draft._set_preference("export_folder", path)

        browse.clicked.connect(browse_folder)
        return card
