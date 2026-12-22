"""BU270: shared AI completion and JSON-reply parsing."""

import pytest

from src.ai import llm
from src.summarization import generator


class Boom(Exception):
    pass


def test_parse_json_list_no_brackets():
    with pytest.raises(Boom, match="Try X"):
        llm.parse_json_list("no list here", error_cls=Boom, retry_hint="Try X")


def test_parse_json_list_bad_json():
    with pytest.raises(Boom):
        llm.parse_json_list("[{oops]", error_cls=Boom, retry_hint="r")


def test_parse_json_list_mixed_items_and_wrapping_text():
    reply = 'Sure:\n```json\n[{"a": 1}, "x", 3, {"b": 2}]\n```'
    assert llm.parse_json_list(reply, error_cls=Boom, retry_hint="r") == [{"a": 1}, {"b": 2}]


def test_parse_json_list_empty_and_none():
    with pytest.raises(Boom):
        llm.parse_json_list(None, error_cls=Boom, retry_hint="r")
    assert llm.parse_json_list("[]", error_cls=Boom, retry_hint="r") == []


def test_clock():
    from datetime import datetime
    ts = datetime(2026, 1, 2, 9, 5, 7).timestamp()
    assert llm.clock(ts) == "09:05:07"


def test_complete_uses_public_generator_method(monkeypatch):
    monkeypatch.setattr(generator.SummaryGenerator, "_call_api",
                        lambda self, messages: ("hello", "model"))
    assert llm.complete([{"role": "user", "content": "x"}]) == "hello"


def test_complete_wraps_summary_error(monkeypatch):
    def fail(self, messages):
        raise generator.SummaryError("down")

    monkeypatch.setattr(generator.SummaryGenerator, "_call_api", fail)
    with pytest.raises(Boom) as info:
        llm.complete([], error_cls=Boom)
    assert str(info.value) == "Could not reach the AI service. Check Settings → AI. (down)"


@pytest.mark.parametrize("module, error", [
    ("src.summarization.enhance", "EnhanceError"),
    ("src.summarization.action_items", "ActionItemError"),
    ("src.study.generator", "StudyError"),
])
def test_feature_default_calls_keep_their_error_class(monkeypatch, module, error):
    import importlib
    mod = importlib.import_module(module)

    def fail(self, messages):
        raise generator.SummaryError("nope")

    monkeypatch.setattr(generator.SummaryGenerator, "_call_api", fail)
    with pytest.raises(getattr(mod, error), match="Check Settings → AI"):
        mod.default_call([])


def test_only_generator_uses_private_call_api():
    import pathlib
    hits = [p for p in pathlib.Path("src").rglob("*.py")
            if "_call_api" in p.read_text(encoding="utf-8")]
    assert [str(p).replace("\\", "/") for p in hits] == ["src/summarization/generator.py"]
