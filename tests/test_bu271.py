"""BU271: repo hygiene, dead code and silent errors."""
import re
import subprocess
from pathlib import Path

from src.storage.database import Database

ROOT = Path(__file__).resolve().parents[1]


def test_recreate_database_removed():
    assert not hasattr(Database, "recreate_database")


def test_no_bare_except_in_src():
    bad = []
    for path in (ROOT / "src").rglob("*.py"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.match(r"\s*except\s*:", line):
                bad.append(f"{path.relative_to(ROOT)}:{n}")
    assert bad == []


def test_venv_and_validation_untracked():
    out = subprocess.run(
        ["git", "ls-files", ".venv", "src/app/workspace/validation"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if out.returncode == 0:
        assert out.stdout.strip() == ""
    assert not (ROOT / "src/app/workspace/validation").exists()
