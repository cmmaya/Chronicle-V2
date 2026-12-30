"""BU188 clipboard setup and preference integration with BU187."""
import json
import shlex
from pathlib import Path
import subprocess
import sys

import pytest
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QCheckBox, QVBoxLayout, QWidget

from src.app.settings_dialog import PixelButton, PixelToggle, SettingsDialog
from src.mcp_server import setup_snippets as snippets
from src.mcp_server.server import ChronicleMcpServer, load_settings
from src.storage.database import Database


@pytest.mark.parametrize("frozen", [False, True])
def test_setup_snippets(monkeypatch, tmp_path, frozen):
    monkeypatch.setattr(snippets, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Chronicle's install" / "Chronicle"))
    result = snippets.setup_snippets()
    entry = json.loads(result["JSON"])["mcpServers"]["chronicle"]
    launch = [entry["command"], *entry["args"]]
    assert launch[0] == sys.executable
    assert launch[-1] == "--mcp"
    assert len(launch) == (2 if frozen else 3)
    if not frozen:
        assert Path(launch[1]).parts[-2:] == ("src", "main.py")
    for client, prefix in (
        ("Claude Code", ["claude", "mcp", "add", "--transport", "stdio", "--scope", "user", "chronicle", "--"]),
        ("Codex", ["codex", "mcp", "add", "chronicle", "--"]),
    ):
        assert shlex.split(result[client]) == prefix + launch


def test_dev_command_starts_stdio_server_from_another_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONICLE_DATA_DIR", str(tmp_path))
    from src import paths

    db = Database(str(paths.db_path()))
    db.connect()
    db.disconnect()
    paths.preferences_path().write_text('{"mcp_enabled": true}', encoding="utf-8")
    entry = json.loads(snippets.setup_snippets()["JSON"])["mcpServers"]["chronicle"]
    launch = [entry["command"], *entry["args"]]
    process = subprocess.run(
        launch, cwd=tmp_path, input='{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n',
        text=True, capture_output=True, timeout=15, check=True,
    )
    response = json.loads(process.stdout)
    assert "get_summary" in {tool["name"] for tool in response["result"]["tools"]}


def test_integration_settings_persist_effective_permissions(tmp_path):
    app = QApplication.instance() or QApplication([])
    page = QWidget()
    layout = QVBoxLayout(page)
    prefs_path = tmp_path / "preferences.json"

    class Harness:
        _window = None

        def _read_preferences(self):
            return json.loads(prefs_path.read_text()) if prefs_path.exists() else {}

        def _update_preferences(self, values):
            prefs_path.write_text(json.dumps(self._read_preferences() | values))

    harness = Harness()
    harness._window = harness
    SettingsDialog._build_integrations(harness, layout)
    checks = {check.text(): check for check in page.findChildren(QCheckBox)}
    toggle = page.findChild(PixelToggle)
    copy = next(button for button in page.findChildren(PixelButton) if button.text() == "Copy setup for Codex")
    assert not toggle.isChecked()
    assert not copy.isEnabled()
    assert not prefs_path.exists()
    assert all(checks[name].isChecked() for name in ("Summaries", "Transcripts", "Screenshot descriptions"))
    assert not checks["Documents (unavailable)"].isEnabled()

    toggle.toggle()
    copy.click()
    assert app.clipboard().text() == snippets.setup_snippets()["Codex"]
    checks["Transcripts"].setChecked(False)
    assert ChronicleMcpServer(None, load_settings(prefs_path)).tool_names == [
        "list_sessions", "get_summary", "list_screenshots", "get_action_items",
    ]
    checks["Screenshot descriptions"].setChecked(False)
    assert ChronicleMcpServer(None, load_settings(prefs_path)).tool_names == [
        "list_sessions", "get_summary", "get_action_items",
    ]
    checks["Summaries"].setChecked(False)
    assert ChronicleMcpServer(None, load_settings(prefs_path)).tool_names == ["list_sessions"]
    checks["Summaries"].setChecked(True)
    checks["get_action_items"].setChecked(False)
    assert ChronicleMcpServer(None, load_settings(prefs_path)).tool_names == ["list_sessions", "get_summary"]
    toggle.toggle()
    assert ChronicleMcpServer(None, load_settings(prefs_path)).tool_names == []
