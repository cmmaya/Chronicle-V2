"""BU274: theme.py holds the only colour tokens."""
import io
import re
import tokenize
from pathlib import Path

from src.app import theme

APP = Path(__file__).resolve().parents[1] / "src" / "app"
HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
# Files allowed to hold hex literals: the theme itself. Add SVG path data or
# asset tables here with a reason if one ever needs a literal.
ALLOW = {"theme.py"}


def _hex_literals(path):
    found = []
    tokens = tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
    for tok in tokens:
        if tok.type in (tokenize.STRING, tokenize.FSTRING_MIDDLE, tokenize.COMMENT):
            found += [(tok.start[0], m.group(0)) for m in HEX.finditer(tok.string)]
    return found


def test_no_hex_literals_outside_theme():
    offenders = []
    for path in sorted(APP.rglob("*.py")):
        rel = path.relative_to(APP).as_posix()
        if rel in ALLOW:
            continue
        offenders += [f"{rel}:{line} {value}" for line, value in _hex_literals(path)]
    assert not offenders, "Use theme.PALETTE tokens instead of:\n" + "\n".join(offenders)


def test_palette_tokens_are_unique_hex_colours():
    tokens = {k: v for k, v in vars(theme.PALETTE).items() if k.isupper()}
    assert tokens
    assert all(re.fullmatch(r"#[0-9A-F]{6}", v) for v in tokens.values())
    assert len(set(tokens.values())) == len(tokens)


def test_palette_tokens_follow_the_active_theme():
    # Tokens are classic colours; theme.hex() maps them like the old literals.
    for mode in (theme.LIGHT, theme.DARK):
        assert theme.REMAP[mode].get(theme.PALETTE.AMBER_200) == theme.SEMANTIC[mode]["surface"]


def test_guard_catches_a_new_literal(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text('X = "#123ABC"\nY = f"color: #ABCDEF; {X}"\n', encoding="utf-8")
    assert [v for _, v in _hex_literals(probe)] == ["#123ABC", "#ABCDEF"]
