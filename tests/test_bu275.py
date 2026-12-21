"""BU275: every backticked path in docs/code_map.md exists; working docs stay small."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_code_map_paths_exist():
    text = (ROOT / "docs" / "code_map.md").read_text(encoding="utf-8")
    paths = [p for p in re.findall(r"`([^`]+)`", text) if "/" in p]
    assert paths
    missing = [p for p in paths if not (ROOT / p).exists()]
    assert not missing, missing


def test_working_docs_stay_small():
    assert (ROOT / "docs" / "current_state.md").stat().st_size < 15_000
    assert (ROOT / "docs" / "devlog.md").stat().st_size < 60_000
