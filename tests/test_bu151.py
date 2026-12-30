"""BU151: the detached window on session documents (replaces the BU117 attachment)."""
import json
import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.detached_harness import DetachedHarness, app

from src.app import window as window_module
from src.assistant.live_qa import answer_instruction
from src.config import LIVE_QA
from src.storage.database import Database

BASELINE = Path(__file__).parent / 'fixtures' / 'prompt_baseline' / 'answer_instructions.json'
SYLLABUS = 'Week 1 covers sampling methods. Week 2 covers the survey critique.'

_app = app()


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / 'chronicle.db'))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def session_id(db):
    return db.create_session('Class', datetime(2026, 10, 5, 21, 0))


# --- the instruction ----------------------------------------------------------

def test_instruction_without_documents_is_the_baseline_for_every_mode():
    golden = json.loads(BASELINE.read_text(encoding='utf-8'))
    assert set(golden) == set(LIVE_QA['answer_instructions'])
    for mode, text in golden.items():
        assert answer_instruction(mode, False) == text
        assert answer_instruction(mode) == text


def test_transcripts_mode_with_documents_uses_the_documents_tier():
    text = answer_instruction('transcripts', True)
    assert text != answer_instruction('transcripts', False)
    assert text.index('From transcripts:') < text.index('From documents:') < text.index('General knowledge:')
    assert 'Documents used:' in text


def test_general_mode_ignores_documents():
    assert answer_instruction('general', True) == answer_instruction('general', False)


# --- the question and the card -------------------------------------------------

@pytest.fixture
def capture(monkeypatch):
    started = []

    class _CapturingThread:
        def __init__(self, **kwargs):
            started.append(kwargs)
            self.finished_signal = _Signal()
            self.error_signal = _Signal()
            self.delta_signal = _Signal()
            self.finished = _Signal()

        def start(self):
            pass

    monkeypatch.setattr(window_module, 'AssistantQueryThread', _CapturingThread)
    return started


def _ask(harness):
    harness._detached_selected_chunks = [0]
    harness._on_answer_selected_chunks()


def _card(harness, capture):
    _ask(harness)
    return next(iter(harness._detached_answer_cards.items()))


def test_documents_label_is_rendered_as_a_label():
    from src.app.pixel_widgets import format_answer_html
    html = format_answer_html('From documents: Friday.')
    assert '<b>' in html and 'From documents:' in html
