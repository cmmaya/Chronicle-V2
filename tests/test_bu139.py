"""BU139: inserted transcript mode in the detached transcripts window."""
import os
from datetime import datetime
from unittest.mock import MagicMock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QVBoxLayout

from src.app.pixel_widgets import PixelToolButton, pixel_empty_hint, pixel_filter_chip
from src.app.window import MainWindow, TranscriptRecord


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


def _bind(host, *names):
    for name in names:
        setattr(host, name, getattr(MainWindow, name).__get__(host))


@pytest.fixture
def host(qapp):
    h = MagicMock()
    h._displaying_inserted_transcript = False
    h._live_qa_mode = 'suggest'
    h._live_qa_answer_mode = 'general'
    h.DETACHED_ANSWERS_HINT = MainWindow.DETACHED_ANSWERS_HINT
    h.DETACHED_ANSWERS_HINT_INSERTED = MainWindow.DETACHED_ANSWERS_HINT_INSERTED
    h._detached_window = object()
    h._detached_inserted_caption = MainWindow._make_inserted_caption(Qt.AlignLeft)
    h._detached_filter_button = PixelToolButton(compact=True)
    h._live_qa_settings_button = PixelToolButton(compact=True)
    h._live_qa_mode_chips = {m: pixel_filter_chip(m) for m in ('manual', 'suggest', 'auto')}
    h._live_qa_answer_mode_chips = {m: pixel_filter_chip(m) for m in ('transcripts', 'general')}
    h._detached_answers_empty = pixel_empty_hint(MainWindow.DETACHED_ANSWERS_HINT)
    h._detached_layout = QVBoxLayout()
    h._detached_layout.addStretch()
    h._detached_transcript_groups = {}
    h._detached_last_end = None
    h._detached_filter_combo = None
    _bind(h, '_sync_detached_inserted_mode', '_sync_live_qa_mode_chips',
          '_sync_live_qa_answer_mode_chips', '_add_transcription_to_detached')
    h._sync_detached_inserted_mode()  # a recorded session is displayed
    return h


def _checked(chips):
    return {m for m, c in chips.items() if c.isChecked()}


def _controls(host):
    return [host._detached_filter_button, host._live_qa_settings_button,
            *host._live_qa_mode_chips.values(), *host._live_qa_answer_mode_chips.values()]


