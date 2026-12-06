"""Clipboard setup for the local Chronicle MCP server."""
import json
import os
import shlex
import sys
from pathlib import Path


def setup_snippets() -> dict[str, str]:
    """Use absolute launch paths so clients can start Chronicle from any folder."""
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        launch = [str(executable), "--mcp"]
    else:
        if executable.name.lower() == "pythonw.exe":
            executable = executable.with_name("python.exe")
        entry_point = Path(__file__).resolve().parents[1] / "main.py"
        launch = [str(executable), str(entry_point), "--mcp"]

    def shell_command(args):
        if os.name == "nt":
            # Windows setup is pasted into PowerShell.
            return " ".join(
                "'" + arg.replace("'", "''") + "'" if index >= len(args) - len(launch)
                else arg for index, arg in enumerate(args)
            )
        return shlex.join(args)

    return {
        "Claude Code": shell_command(
            ["claude", "mcp", "add", "--transport", "stdio", "--scope", "user", "chronicle", "--", *launch]
        ),
        "Codex": shell_command(["codex", "mcp", "add", "chronicle", "--", *launch]),
        "JSON": json.dumps({"mcpServers": {"chronicle": {
            "command": launch[0], "args": launch[1:],
        }}}, indent=2),
    }
