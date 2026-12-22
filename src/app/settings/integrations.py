"""Settings > Summary and Integrations page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from PySide6.QtWidgets import QApplication, QCheckBox
from .common import (
    MUTED, CREAM, PixelToggle, _label, _centered_button, _SettingCard,
)


class IntegrationsPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_summary(self, layout) -> str:
        """Settings → Summary (BU233): templates, defaults and auto-summary."""
        from ..templates_dialog import TemplatesPage

        manager = getattr(self._window, "session_manager", None)
        if getattr(manager, "db", None) is None:
            self.summary_toggle = self._action_toggle(self._window.auto_summary_action, "auto_summary_after_stop")
            layout.addWidget(_SettingCard("Summarize after a session ends",
                                          "Make a summary as soon as transcription finishes.",
                                          self.summary_toggle))
            return "Open your local session library to manage summary templates."
        page = TemplatesPage(self._window, draft=self.draft)
        self.summary_toggle = page.auto_summary
        layout.addWidget(page)
        return ("What summaries contain (templates made of sections) and when they are made. "
                "A folder's own template comes before the default.")

    def _build_integrations(self, layout) -> str:
        from ...mcp_server.server import ALL_TOOLS, PREF_ENABLED, PREF_TOOLS, PREF_TRANSCRIPTS
        from ...mcp_server.setup_snippets import setup_snippets

        prefs = self.draft._read_preferences()
        enabled = prefs.get(PREF_ENABLED) is True
        saved_tools = prefs.get(PREF_TOOLS)
        if not isinstance(saved_tools, list):
            saved_tools = ALL_TOOLS
        categories = prefs.get("mcp_data_access", {})
        if not isinstance(categories, dict):
            categories = {}
        selected_tools = prefs.get("mcp_selected_tools", saved_tools)
        if not isinstance(selected_tools, (list, tuple)):
            selected_tools = saved_tools

        card = _SettingCard("AI coding tools", "Give connected tools read-only access to your local sessions.")
        toggle = PixelToggle(enabled)
        toggle.setAccessibleName("Enable AI coding tools")
        card.body.addWidget(_SettingCard(
            "Enable AI coding tools", "Allow configured clients to connect to Chronicle.", toggle))

        permissions = (
            ("summaries", "Summaries", "Read session summaries and generated action items.",
             any(tool in saved_tools for tool in ("get_summary", "ask_session", "search_sessions", "get_action_items"))),
            ("transcripts", "Transcripts", "Read spoken text from sessions.",
             prefs.get(PREF_TRANSCRIPTS, not enabled) is True),
            ("screenshots", "Screenshot descriptions", "Read screenshot descriptions and metadata.",
             any(tool in saved_tools for tool in ("list_screenshots", "ask_session"))),
        )
        checks = {}
        card.body.addWidget(_label("What agents may read", CREAM, 10, bold=True))
        for key, label, hint, default in permissions:
            check = QCheckBox(label)
            check.setChecked(categories.get(key, default) is True)
            check.setToolTip(hint)
            checks[key] = check
            card.body.addWidget(check)
        documents = QCheckBox("Documents (unavailable)")
        documents.setEnabled(False)
        documents.setToolTip("The Chronicle integration cannot read attached documents.")
        card.body.addWidget(documents)

        # Some tools return multiple data types. Search also matches transcript
        # text and session Q&A uses it to select related screenshots.
        requirements = {
            "get_summary": ("summaries",),
            "get_action_items": ("summaries",),
            "search_sessions": ("summaries", "transcripts"),
            "get_transcript": ("transcripts",),
            "list_screenshots": ("screenshots",),
            "ask_session": ("summaries", "transcripts", "screenshots"),
            "list_sessions": (),
        }
        card.body.addWidget(_label("Tools exposed", CREAM, 10, bold=True))
        card.body.addWidget(_label("A tool is available when all its required data is allowed.", MUTED, 9))
        tool_checks = {}
        for name in ALL_TOOLS:
            check = QCheckBox(name)
            check.setChecked(name in selected_tools)
            tool_checks[name] = check
            card.body.addWidget(check)

        notice = _label("", MUTED, 9, wrap=True)
        snippets = setup_snippets()

        def copy_setup(key):
            QApplication.clipboard().setText(snippets[key])
            notice.setText("Copied. Paste the JSON into your client's MCP configuration."
                           if key == "JSON" else
                           "Copied. Run the command in PowerShell on Windows or your terminal on macOS/Linux, then restart your client.")

        buttons = []
        for key, label in (("Claude Code", "Copy setup for Claude Code"),
                           ("Codex", "Copy setup for Codex"),
                           ("JSON", "Copy JSON for other tools")):
            button = _centered_button(label, 240)
            button.clicked.connect(lambda _checked=False, target=key: copy_setup(target))
            card.body.addWidget(button)
            buttons.append(button)
        card.body.addWidget(notice)

        def refresh():
            for name, check in tool_checks.items():
                required = requirements[name]
                check.setEnabled(all(checks[key].isChecked() for key in required))
                titles = [checks[key].text() for key in required]
                check.setToolTip("Requires " + ", ".join(titles) if titles else "Lists session names and dates.")
            for button in buttons:
                button.setEnabled(toggle.isChecked())

        def save():
            refresh()
            access = {key: check.isChecked() for key, check in checks.items()}
            self.draft._update_preferences({
                PREF_ENABLED: toggle.isChecked(),
                PREF_TRANSCRIPTS: access["transcripts"],
                PREF_TOOLS: [name for name, check in tool_checks.items() if check.isEnabled() and check.isChecked()],
                "mcp_data_access": access,
                "mcp_selected_tools": [name for name, check in tool_checks.items() if check.isChecked()],
            })
            notice.setText("Restart any connected clients to apply these changes.")

        for check in (*checks.values(), *tool_checks.values()):
            check.toggled.connect(save)
        toggle.toggled.connect(save)
        refresh()
        layout.addWidget(card)
        return "Choose what clients can read. Restart them after changing access."
