"""Companion Transcript view (BU225).

The live transcript as grouped bubbles (speaker, HH:MM). Click or drag over
chunks to select them (the main window's gestures, ``resolve_chunk_selection``);
a small floating bar offers **Explain** and **Copy**. Spoken questions are
detected and answered automatically (:mod:`auto_answer`, switched on and off in
the view); their chunks get a small marker that shows the answer. Answers and
explanations appear in the answer deck at the bottom of this view, right above
the "Ask anything" bar, one at a time (‹ › or the Left/Right keys).
Auto-scrolls while at the bottom; "Jump to live" brings it back otherwise.
"""
from __future__ import annotations

from ..theme import PALETTE as _C
from datetime import timedelta

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from .answer_deck import AnswerDeck
from .auto_answer import NO_KEY_HINT, AutoAnswer
from .. import theme
from ..ui_kit import view_qss
from .views import CompanionView, placeholder_label

EXPLAIN_CONTEXT_SECONDS = 60
DECK_MAX_SHARE = 0.5  # the answer deck never takes more than half the view
FLASH_MS = 1400

MARK_STYLE = f"""
QPushButton#CompanionQuestionMark {{
    color: {_C.BLUE_850_A}; background: {_C.AMBER_150_B}; border: 1px solid {_C.AMBER_150_B}; border-radius: 6px;
    font-family: "Courier New"; font-size: 10px; font-weight: 700; padding: 0px 4px;
}}
"""

STYLE = f"""
QScrollArea#CompanionTranscriptScroll {{ background: transparent; border: none; }}
QWidget#CompanionTranscriptList {{ background: transparent; }}
QFrame#CompanionBubble {{
    background: {_C.BLUE_850_C};
    border: 1px solid {_C.BLUE_600};
    border-radius: 8px;
}}
QFrame#CompanionBubble[source="mic"] {{ background: {_C.BLUE_750_E}; }}
QLabel#CompanionBubbleHeader {{
    color: {_C.BLUE_300}; background: transparent; border: none;
    font-family: "Courier New"; font-size: 11px; font-weight: 700;
}}
QLabel#CompanionChunk {{
    color: {_C.AMBER_150_C}; background: transparent; border: 1px solid transparent;
    border-radius: 4px; padding: 1px 2px;
    font-family: "Courier New"; font-size: 14px;
}}
QLabel#CompanionChunk[question="true"] {{ border-left: 2px solid {_C.AMBER_150_B}; }}
QLabel#CompanionChunk[selected="true"] {{ background: {_C.BLUE_600_A}; border-color: {_C.BLUE_450}; }}
QLabel#CompanionChunk[flash="true"] {{ background: {_C.BLUE_550}; border-color: {_C.AMBER_150_B}; }}
QFrame#CompanionSelectionBar {{
    background: {_C.BLUE_850_C}; border: 2px solid {_C.BLUE_450}; border-radius: 8px;
}}
QPushButton#CompanionSelectionButton, QPushButton#CompanionJumpLive {{
    color: {_C.AMBER_150_C}; background: {_C.BLUE_600_A}; border: 2px solid {_C.BLUE_500_A}; border-radius: 6px;
    font-family: "Courier New"; font-size: 12px; font-weight: 700; padding: 2px 10px;
}}
QPushButton#CompanionSelectionButton:hover, QPushButton#CompanionJumpLive:hover {{
    background: {_C.BLUE_550}; border-color: {_C.BLUE_450};
}}
QLabel#CompanionAiHint {{
    color: {_C.AMBER_150_B}; background: transparent; border: none;
    font-family: "Courier New"; font-size: 12px;
}}
"""


def speaker_label(record) -> str:
    if getattr(record, "speaker", None):
        return f"Speaker {record.speaker}"
    return "You" if record.source == "mic" else "Others"


class _TranscriptList(QWidget):
    """The bubbles' column; ``toPlainText()`` gives every chunk's line."""

    def __init__(self, view):
        super().__init__()
        self.setObjectName("CompanionTranscriptList")
        self._view = view
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 4, 0)
        self.column.setSpacing(8)
        self.column.addStretch(1)

    def toPlainText(self) -> str:
        return "\n".join(r.display_text for r in self._view.records)


class _ChunkFilter(QObject):
    """Press / drag / release on chunk labels -> the view's selection."""

    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def eventFilter(self, obj, event):
        kind = event.type()
        index = obj.property("recordIndex")
        if index is None:
            return False
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._view.setFocus(Qt.MouseFocusReason)  # Left/Right browse answers
            self._view._select(int(index), event.modifiers())
            self._view._dragging = True
            return True
        if kind == QEvent.MouseMove and self._view._dragging:
            target = self._view._chunk_at(obj.mapToGlobal(event.position().toPoint()))
            if target is not None:
                self._view._select(target, event.modifiers(), extending=True)
            return True
        if kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self._view._dragging = False
            self._view._place_selection_bar()
            return True
        return False


class TranscriptView(CompanionView):
    name = "transcript"
    title = "Transcript"
    icon = "transcript"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CompanionReading")
        self.setStyleSheet(view_qss("transcript"))
        self.records: list = []
        self.chunks: dict = {}        # record index -> QLabel
        self.selected: list = []
        self._anchor = None
        self._dragging = False
        self._group = None            # open bubble: {"frame", "source", "speaker", ...}
        self._answers: dict = {}      # record index -> chat entry
        self._filter = _ChunkFilter(self)
        self.auto_answer = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px('sm', 6))
        self.ai_hint = QLabel(f'<a href="settings" style="color:{theme.semantic('focus')}">{NO_KEY_HINT}</a>')
        self.ai_hint.setObjectName("CompanionAiHint")
        self.ai_hint.setWordWrap(True)
        self.ai_hint.setToolTip("Opens the main window; Settings are under its menu.")
        self.ai_hint.linkActivated.connect(lambda _l: self.bridge and self.bridge.open_main_window())
        self.ai_hint.hide()
        layout.addWidget(self.ai_hint)
        self.empty = placeholder_label("The transcript appears here as people speak.")
        layout.addWidget(self.empty)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("CompanionTranscriptScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text = _TranscriptList(self)
        self.scroll.setWidget(self.text)
        self.scroll.viewport().setStyleSheet("background: transparent;")
        layout.addWidget(self.scroll, 1)
        self.deck = AnswerDeck(self)
        self.deck.auto_toggled.connect(self._on_auto_toggled)
        self.deck.on_link = self._on_deck_link
        layout.addWidget(self.deck)
        self.setFocusPolicy(Qt.ClickFocus)
        for key, step in ((Qt.Key_Left, self.deck.previous), (Qt.Key_Right, self.deck.next)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(step)
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(self._sync_jump_button)
        bar.rangeChanged.connect(self._on_range_changed)
        self._follow = True

        # Floating controls, deliberately outside the layout.
        self.selection_bar = QFrame(self)
        self.selection_bar.setObjectName("CompanionSelectionBar")
        row = QHBoxLayout(self.selection_bar)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(4)
        self.explain_button = QPushButton("Explain")
        self.explain_button.setToolTip(
            "Answer the selected question, or explain the idea, below the transcript")
        self.copy_button = QPushButton("Copy")
        self.copy_button.setToolTip("Copy the selected lines")
        for button in (self.explain_button, self.copy_button):
            button.setObjectName("CompanionSelectionButton")
            button.setCursor(Qt.PointingHandCursor)
            row.addWidget(button)
        self.explain_button.clicked.connect(self.explain_selection)
        self.copy_button.clicked.connect(self.copy_selection)
        self.selection_bar.hide()

        self.jump_button = QPushButton("Jump to live ↓", self)
        self.jump_button.setObjectName("CompanionJumpLive")
        self.jump_button.setCursor(Qt.PointingHandCursor)
        self.jump_button.clicked.connect(self.jump_to_live)
        self.jump_button.hide()
        self._sync_empty()

    # -- lifecycle ------------------------------------------------------------

    def attach(self, bridge, shell):
        super().attach(bridge, shell)
        bridge.transcript_record.connect(self._on_record)
        self.auto_answer = AutoAnswer(bridge, lambda: self.deck, parent=self)
        self.auto_answer.question_marked.connect(self._mark_question)
        self.auto_answer.detection_failed.connect(self.deck.set_status)
        self.auto_answer.detection_ok.connect(lambda: self.deck.set_status(""))
        self.deck.bridge = bridge

    def set_session(self, session_id):
        super().set_session(session_id)
        self._reset()
        for index, record in enumerate(self.bridge.transcript_records()):
            self._add_record(record, index)
        self._follow = True
        self.deck.session_id = session_id
        self._start_auto_answer(session_id)

    def clear(self):
        super().clear()
        if self.auto_answer is not None:
            self.auto_answer.stop()
        self._reset()

    def _start_auto_answer(self, session_id):
        if self.auto_answer is None:
            return
        self.auto_answer.start(session_id)
        missing = not self.auto_answer.available()
        self.ai_hint.setVisible(missing)
        self.deck.set_auto(self.auto_answer.enabled() and not missing)
        self.deck.auto_switch.setEnabled(not missing)
        chat = self.shell.view("chat") if self.shell else None
        set_hint = getattr(chat, "set_ai_hint", None)
        if callable(set_hint):
            set_hint(NO_KEY_HINT if missing else "")

    def _reset(self):
        self.records = []
        self.chunks = {}
        self.selected = []
        self._anchor = None
        self._group = None
        self._answers = {}
        self.deck.clear()
        column = self.text.column
        while column.count() > 1:
            item = column.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.selection_bar.hide()
        self.jump_button.hide()
        self._sync_empty()

    def _sync_empty(self):
        has = bool(self.records)
        self.empty.setVisible(not has)
        self.scroll.setVisible(has)

    # -- building ---------------------------------------------------------------

    def _on_record(self, record, index):
        if self.session_id is not None:
            self._add_record(record, index)

    def _add_record(self, record, index):
        from ..window import should_extend_group  # lazy: window.py imports the companion

        while len(self.records) <= index:
            self.records.append(None)
        self.records[index] = record
        group = self._group
        same = (group is not None and group["source"] == record.source
                and group["speaker"] == getattr(record, "speaker", None))
        if not (same and should_extend_group(group, record.start_dt, record.end_dt)):
            group = self._group = self._new_bubble(record)
        else:
            group["last_end"] = record.end_dt
        label = QLabel(record.text)
        label.setObjectName("CompanionChunk")
        label.setWordWrap(True)
        label.setProperty("recordIndex", index)
        label.setCursor(Qt.IBeamCursor)
        label.installEventFilter(self._filter)
        group["body"].addWidget(label)
        self.chunks[index] = label
        self._sync_empty()

    def _new_bubble(self, record) -> dict:
        frame = QFrame()
        frame.setObjectName("CompanionBubble")
        frame.setProperty("source", record.source)
        body = QVBoxLayout(frame)
        body.setContentsMargins(theme.px('sm', 10), theme.px('sm', 6), theme.px('sm', 10), 8)
        body.setSpacing(theme.px('xs', 2))
        header_row = QHBoxLayout()
        header_row.setSpacing(theme.px('sm', 6))
        when = record.start_dt.strftime("%H:%M") if record.start_dt else ""
        header = QLabel(f"{speaker_label(record)}  {when}".strip())
        header.setObjectName("CompanionBubbleHeader")
        header_row.addWidget(header)
        header_row.addStretch(1)
        body.addLayout(header_row)
        column = self.text.column
        column.insertWidget(column.count() - 1, frame)
        return {"frame": frame, "body": body, "header": header_row, "source": record.source,
                "speaker": getattr(record, "speaker", None), "start_dt": record.start_dt,
                "last_end": record.end_dt}

    # -- scrolling ------------------------------------------------------------

    def _at_bottom(self) -> bool:
        bar = self.scroll.verticalScrollBar()
        return bar.value() >= bar.maximum() - 4

    def _on_range_changed(self, _low, high):
        if self._follow:
            self.scroll.verticalScrollBar().setValue(high)
        self._sync_jump_button()

    def _sync_jump_button(self, *_):
        if not self._dragging:
            self._follow = self._at_bottom()
        show = not self._follow and bool(self.records)
        self.jump_button.setVisible(show)
        if show:
            self.jump_button.adjustSize()
            self.jump_button.move((self.width() - self.jump_button.width()) // 2,
                                  self.height() - self.jump_button.height() - 8)
            self.jump_button.raise_()
        if self.selection_bar.isVisible():
            self._place_selection_bar()

    def jump_to_live(self):
        self._follow = True
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.jump_button.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.deck.setMaximumHeight(max(120, int(self.height() * DECK_MAX_SHARE)))
        self._sync_jump_button()

    # -- answers ----------------------------------------------------------------

    def _on_auto_toggled(self, on: bool):
        if self.auto_answer is None:
            return
        listening = self.auto_answer.set_enabled(on)
        if on and not listening and self.session_id is not None \
                and not self.auto_answer.available():
            self.deck.set_auto(False)
            self.deck.set_status(NO_KEY_HINT)

    def _on_deck_link(self, href: str):
        kind, _, value = href.partition(":")
        if kind == "t":
            for index, record in enumerate(self.records):
                start = getattr(record, "start_dt", None) if record is not None else None
                if start is not None and start.strftime("%H:%M:%S").startswith(value.zfill(5)):
                    self.flash_record(index)
                    return
            return
        chat = self.shell.view("chat") if self.shell else None
        if chat is not None and hasattr(chat, "_on_link"):
            chat._on_link(href)

    # -- selection -------------------------------------------------------------

    def _order(self) -> list:
        return sorted(self.chunks)

    def _select(self, clicked, modifiers=Qt.NoModifier, extending=False):
        from ..window import resolve_chunk_selection

        self.selected, self._anchor = resolve_chunk_selection(
            self._order(), self.selected, self._anchor, clicked, modifiers, extending)
        self._paint_selection()

    def _paint_selection(self):
        for index, label in self.chunks.items():
            on = index in self.selected
            if bool(label.property("selected")) != on:
                label.setProperty("selected", on)
                label.style().unpolish(label)
                label.style().polish(label)
        if not self.selected:
            self.selection_bar.hide()

    def select_records(self, indices) -> None:
        """Select exactly ``indices`` (tests, and a click that is not a drag)."""
        indices = [i for i in indices if i in self.chunks]
        if not indices:
            self.selected, self._anchor = [], None
            self._paint_selection()
            return
        self._select(indices[0])
        if len(indices) > 1:
            self._select(indices[-1], extending=True)
        self._place_selection_bar()

    def _chunk_at(self, global_pos: QPoint):
        widget = QApplication.widgetAt(global_pos)
        while widget is not None and widget.property("recordIndex") is None:
            widget = widget.parentWidget()
        return None if widget is None else int(widget.property("recordIndex"))

    def _place_selection_bar(self):
        if not self.selected:
            self.selection_bar.hide()
            return
        label = self.chunks.get(self.selected[-1])
        if label is None:
            return
        self.selection_bar.adjustSize()
        bottom = label.mapTo(self, QPoint(0, label.height()))
        y = bottom.y() + 4
        if y + self.selection_bar.height() > self.height():
            y = label.mapTo(self, QPoint(0, 0)).y() - self.selection_bar.height() - 4
        x = max(0, min(bottom.x(), self.width() - self.selection_bar.width()))
        self.selection_bar.move(x, max(0, y))
        self.selection_bar.show()
        self.selection_bar.raise_()

    def selected_text(self) -> str:
        return " ".join(self.records[i].text for i in self.selected if self.records[i] is not None)

    def copy_selection(self):
        text = self.selected_text()
        if text:
            QApplication.clipboard().setText(text)
        self.selection_bar.hide()

    def explain_selection(self):
        """Answer or explain the selection, with ~60 s of earlier talk, in the deck."""
        quote = self.selected_text()
        if not quote:
            return None
        chosen = [self.records[i] for i in self.selected if self.records[i] is not None]
        first = min(self.selected)
        start = chosen[0].start_dt
        earlier = []
        for record in self.records[:first]:
            if record is None:
                continue
            if start is None or record.start_dt is None or \
                    record.start_dt >= start - timedelta(seconds=EXPLAIN_CONTEXT_SECONDS):
                earlier.append(record)
        if start is None:
            earlier = earlier[-12:]
        entry = self.deck.explain(quote, earlier + chosen)
        self.selection_bar.hide()
        self.setFocus(Qt.OtherFocusReason)  # so Left/Right browse the answers
        return entry

    # -- questions --------------------------------------------------------------

    def _mark_question(self, indices, entry):
        indices = [i for i in indices if i in self.chunks]
        if not indices:
            return
        last = max(indices)
        for index in indices:
            label = self.chunks[index]
            label.setProperty("question", True)
            label.style().unpolish(label)
            label.style().polish(label)
            self._answers[index] = entry
        bubble = self.chunks[last].parentWidget()
        layout = bubble.layout() if bubble is not None else None
        header = layout.itemAt(0).layout() if layout is not None and layout.count() else None
        if header is not None:
            mark = QPushButton("?")
            mark.setObjectName("CompanionQuestionMark")
            mark.setStyleSheet(MARK_STYLE)
            mark.setCursor(Qt.PointingHandCursor)
            mark.setToolTip("Heard as a question - show its answer below")
            mark.clicked.connect(lambda _c=False, i=last: self.open_answer(i))
            header.addWidget(mark)

    def open_answer(self, index) -> bool:
        """Bring the answer to the question heard at ``index`` to the deck's front."""
        entry = self._answers.get(index)
        if entry is None:
            return False
        self.setFocus(Qt.OtherFocusReason)
        return self.deck.show_entry(entry)

    def flash_record(self, index) -> bool:
        """Show this view, scroll to chunk ``index`` and highlight it briefly."""
        label = self.chunks.get(index)
        if label is None:
            return False
        if self.shell is not None:
            self.shell.show_view("transcript")
        self._follow = False
        self.scroll.ensureWidgetVisible(label)
        if theme.reduced_motion():
            return True
        label.setProperty("flash", True)
        label.style().unpolish(label)
        label.style().polish(label)

        def done(target=label):
            try:
                target.setProperty("flash", False)
                target.style().unpolish(target)
                target.style().polish(target)
            except RuntimeError:  # the chunk went away with its session
                pass

        QTimer.singleShot(FLASH_MS, done)
        return True


VIEW_CLASS = TranscriptView
