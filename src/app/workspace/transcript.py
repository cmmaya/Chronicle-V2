"""Windowed rich-text reader for saved transcripts."""
from bisect import bisect_right
from dataclasses import dataclass
from html import escape
from urllib.parse import quote

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QScrollArea, QTextBrowser, QTextEdit, QVBoxLayout, QWidget,
)

from .. import theme
from ...audio.session_audio import SAMPLE_RATE
from .playback import _color


@dataclass(frozen=True)
class TranscriptLine:
    text: str
    timestamp_text: str = ""
    timestamp: float | None = None
    end: float | None = None
    chunk: str = ""
    speaker: str = ""
    speaker_id: int | None = None

    @property
    def playback_key(self):
        # Speaker turns can begin partway through their source audio file.
        return "" if self.speaker_id else self.chunk

    def html(self, playback_links, rename_speakers):
        stamp = escape(self.timestamp_text)
        if stamp and playback_links and self.timestamp is not None:
            chunk = quote(self.playback_key, safe="")
            stamp = (f'<a style="color: {_color("muted")}; text-decoration: none" title="Play from {stamp}" '
                     f'href="playback:{self.timestamp}?chunk={chunk}">▶ {stamp}</a>')
        speaker = escape(self.speaker)
        if speaker and rename_speakers and self.speaker_id:
            speaker = (f'<a style="color: {_color("muted")}; text-decoration: none" title="Rename speaker" '
                       f'href="speaker:{self.speaker_id}">{speaker}</a>')
        text = escape(self.text).replace("\n", "<br>")
        meta = " · ".join(part for part in (stamp, speaker) if part)
        if meta:
            text = f'<span style="font-size: 13px; color: {_color("muted")}">{meta}</span><br>{text}'
        return f'<p style="margin: 4px 0 12px; line-height: 135%">{text}</p>'


class TranscriptPositionIndex:
    def __init__(self, lines, timeline):
        clip_ends = {clip.segment.key: clip.last / SAMPLE_RATE
                     for track in timeline.tracks for clip in track.clips}
        spans = []
        for index, line in enumerate(lines):
            if line.timestamp is None:
                continue
            start = timeline.seek_timestamp(line.timestamp, line.playback_key)
            if line.end is None:
                end = clip_ends.get(line.chunk, start)
            else:
                end = start + max(0, line.end - line.timestamp)
                end = min(end, clip_ends.get(line.chunk, timeline.duration))
            spans.append((start, max(start, min(end, timeline.duration)), index))
        self.spans = sorted(spans)
        self.starts = [start for start, _, _ in self.spans]
        self.farthest = []
        farthest = None
        for span in self.spans:
            if farthest is None or span[1] >= farthest[1]:
                farthest = span
            self.farthest.append(farthest)

    def nearest(self, position):
        if not self.spans:
            return None
        after = bisect_right(self.starts, position)
        if after == 0:
            return self.spans[0][2]
        previous = self.spans[after - 1]
        if position <= previous[1]:
            return previous[2]
        previous = self.farthest[after - 1]
        if after < len(self.spans) and self.starts[after] - position < position - previous[1]:
            return self.spans[after][2]
        return previous[2]


class _TranscriptText(QTextBrowser):
    """Fit a bounded document into the outer scroll area."""
    scrolled = Signal(object)

    def __init__(self, html, parent):
        super().__init__(parent)
        self._seek_block = None
        self._hover = None
        self._find_selections = []
        self.viewport().setMouseTracking(True)
        self.setOpenLinks(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(theme.NATIVE_QSS + f"""
            QTextBrowser {{
                border: none; background: {_color('canvas')};
                color: {_color('text')}; font-size: 16px;
                selection-background-color: {_color('action')};
                selection-color: {_color('on_action')};
            }}
        """)
        self.ensurePolished()
        self.setHtml(html)
        self.document().setDocumentMargin(12)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._seek_block is None:
            return
        block = self.document().findBlockByNumber(self._seek_block)
        if not block.isValid():
            return
        bounds = self.document().documentLayout().blockBoundingRect(block)
        card = QRectF(5, bounds.top() - 3, self.viewport().width() - 10, bounds.height() + 6)
        if not card.intersects(QRectF(event.rect())):
            return
        accent = QColor(_color("focus"))
        tint = QColor(accent)
        tint.setAlpha(25)
        with QPainter(self.viewport()) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(tint)
            painter.drawRoundedRect(card, 8, 8)
            painter.setBrush(accent)
            painter.drawRoundedRect(QRectF(6, card.top() + 6, 3, max(0, card.height() - 12)), 1.5, 1.5)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        point = event.position().toPoint()
        cursor = self.cursorForPosition(point)
        block = cursor.block()
        layout = block.layout()
        hover = None
        if block.isValid() and layout.lineCount() and "\u2028" in block.text():
            first = layout.lineAt(0)
            origin = self.document().documentLayout().blockBoundingRect(block).topLeft()
            metadata = first.naturalTextRect().translated(origin)
            if metadata.contains(event.position()):
                hover = block.blockNumber()
        self._set_hover(hover)

    def leaveEvent(self, event):
        self._set_hover(None)
        super().leaveEvent(event)

    def _set_hover(self, block_number):
        if block_number != self._hover:
            self._hover = block_number
            self._apply_selections()

    def decorate(self, seek_block, find_selections):
        self._seek_block = seek_block
        self._find_selections = find_selections
        self._apply_selections()
        self.viewport().update()

    def _apply_selections(self):
        selections = list(self._find_selections)
        if self._hover is not None:
            block = self.document().findBlockByNumber(self._hover)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(block)
            end = block.text().index("\u2028")
            selection.cursor.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor, end)
            selection.format.setForeground(QColor(_color("focus")))
            selections.append(selection)
        self.setExtraSelections(selections)

    def wheelEvent(self, event):
        self.scrolled.emit(event)

    def fit(self, width):
        self.document().setTextWidth(max(1, width))
        self.setFixedHeight(max(1, int(self.document().size().height() + 1)))

    def sizeHint(self):
        return QSize(0, self.minimumHeight())


class SavedTranscript(QScrollArea):
    """Keep rich text layout proportional to the viewport, with estimated heights elsewhere."""
    BLOCK_SIZE = 24
    ROW_ESTIMATE = 66

    def __init__(self, player, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setStyleSheet(theme.scrollbar_qss() + f"""
            SavedTranscript {{ border: none; background: {_color('canvas')}; }}
        """)
        self.setAccessibleName("Saved transcript")
        self.player = player
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._refresh)
        self.verticalScrollBar().valueChanged.connect(self._schedule)
        player.positionSeeked.connect(self._seek)
        player.sessionChanged.connect(self._session_changed)
        self.set_lines(None, ())

    def set_lines(self, session_id, lines, *, playback_links=True, rename=None):
        self.session_id = session_id
        self.lines = lines
        self._links = playback_links
        self._rename = rename
        self._timeline = None
        self._positions = None
        self.seek_index = self.find_index = None
        self._pending_reveal = None
        self._find_terms = ()
        self._browsers = {}
        self._selected_browser = None
        self._slots = []
        self._body = QWidget()
        self._body.setStyleSheet(f"background: {_color('canvas')};")
        self._layout = QVBoxLayout(self._body)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        for start in range(0, len(lines), self.BLOCK_SIZE):
            slot = QWidget()
            slot.setFixedHeight(min(self.BLOCK_SIZE, len(lines) - start) * self.ROW_ESTIMATE)
            self._slots.append(slot)
            self._layout.addWidget(slot)
        self._layout.addStretch()
        self._sync_geometry()
        self.setWidget(self._body)
        self.verticalScrollBar().setValue(0)
        if lines and self.player.last_seek and self.player.last_seek[0] == session_id:
            self._seek(*self.player.last_seek)
        elif self.isVisible():
            self._refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule()

    def showEvent(self, event):
        super().showEvent(event)
        index, self._pending_reveal = self._pending_reveal, None
        if index is None:
            self._refresh()
        else:
            self._reveal(index)

    def _sync_geometry(self):
        self._body.setMinimumHeight(self._layout.minimumSize().height())
        self._layout.activate()

    def _schedule(self):
        if self.isVisible():
            self._timer.start(0)

    def _block_at(self, offset):
        low, high = 0, len(self._slots)
        while low < high:
            middle = (low + high) // 2
            if self._slots[middle].geometry().bottom() < offset:
                low = middle + 1
            else:
                high = middle
        return min(low, len(self._slots) - 1)

    def _populate(self, number):
        slot = self._slots[number]
        browser = self._browsers.get(number)
        if browser is None:
            start = number * self.BLOCK_SIZE
            html = "".join(line.html(self._links, self._rename)
                           for line in self.lines[start:start + self.BLOCK_SIZE])
            browser = self._browsers[number] = _TranscriptText(html, slot)
            browser.anchorClicked.connect(self._activate)
            browser.scrolled.connect(self.wheelEvent)
            browser.selectionChanged.connect(self._selection_changed)
            self._decorate(number)
            browser.show()
        width = self.viewport().width()
        if browser.width() != width or browser.height() != slot.height():
            browser.setFixedWidth(width)
            browser.fit(width)
            slot.setFixedHeight(browser.height())
        return browser

    def _refresh(self):
        if not self._slots or not self.isVisible():
            return
        self._layout.activate()
        bar = self.verticalScrollBar()
        first = self._block_at(bar.value())
        last = self._block_at(bar.value() + self.viewport().height())
        anchor = bar.value() - self._slots[first].y()
        wanted = range(max(0, first - 1), min(len(self._slots), last + 2))
        for number in wanted:
            self._populate(number)
        for number in tuple(self._browsers):
            browser = self._browsers[number]
            if (number not in wanted and browser is not self._selected_browser
                    and QWidget.mouseGrabber() is not browser.viewport()):
                browser.hide()
                browser.deleteLater()
                del self._browsers[number]
        self._sync_geometry()
        bar.setValue(self._slots[first].y() + min(anchor, self._slots[first].height() - 1))

    def _selection_changed(self):
        browser = self.sender()
        if browser.textCursor().hasSelection():
            previous = self._selected_browser
            self._selected_browser = browser
            if previous is not None and previous is not browser:
                cursor = previous.textCursor()
                cursor.clearSelection()
                previous.setTextCursor(cursor)
        elif browser is self._selected_browser:
            self._selected_browser = None

    def _activate(self, url):
        if self.session_id != self.player.session_id:
            return
        if url.scheme() == "speaker" and self._rename:
            speaker = int(url.path())
            name = next(line.speaker for line in self.lines if line.speaker_id == speaker)
            self._rename(self.session_id, speaker, name)
        else:
            self.player.activate_link(url)

    def _session_changed(self):
        self.seek_index = None
        self._pending_reveal = None
        self._timeline = self._positions = None
        self._update_highlights()

    def _seek(self, session_id, timeline, position):
        if self.session_id != session_id:
            return
        if timeline is not self._timeline:
            self._positions = TranscriptPositionIndex(self.lines, timeline)
            self._timeline = timeline
        self.seek_index = self._positions.nearest(position)
        self._reveal(self.seek_index)

    def show_find(self, index, terms=()):
        self.find_index, self._find_terms = index, terms
        self._reveal(index)

    def _reveal(self, index):
        self._update_highlights()
        if index is None:
            return
        if not self.isVisible():
            self._pending_reveal = index
            return
        number, offset = divmod(index, self.BLOCK_SIZE)
        for neighbor in range(max(0, number - 1), min(len(self._slots), number + 2)):
            self._populate(neighbor)
        self._sync_geometry()
        browser = self._browsers[number]
        block = browser.document().findBlockByNumber(offset)
        rect = browser.document().documentLayout().blockBoundingRect(block)
        top = self._slots[number].y() + int(rect.top())
        bottom = self._slots[number].y() + int(rect.bottom() + 1)
        bar = self.verticalScrollBar()
        if top < bar.value() or bottom > bar.value() + self.viewport().height():
            bar.setValue(top - 16)
        self._refresh()

    def _update_highlights(self):
        for number in self._browsers:
            self._decorate(number)

    def _decorate(self, number):
        browser = self._browsers[number]
        selections = []
        for index, color in ((self.find_index, _color("focus")),):
            if index is None or index // self.BLOCK_SIZE != number:
                continue
            block = browser.document().findBlockByNumber(index % self.BLOCK_SIZE)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(block)
            selection.cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            selection.format.setProperty(QTextFormat.FullWidthSelection, True)
            selection.format.setBackground(QColor(color))
            if index == self.find_index and color == _color("focus"):
                selection.format.setForeground(QColor(_color("canvas")))
            selections.append(selection)
        if self.find_index is not None and self.find_index // self.BLOCK_SIZE == number:
            block = browser.document().findBlockByNumber(self.find_index % self.BLOCK_SIZE)
            for term in self._find_terms:
                cursor = browser.document().find(term, block.position())
                while not cursor.isNull() and cursor.block() == block:
                    selection = QTextEdit.ExtraSelection()
                    selection.cursor = cursor
                    selection.format.setBackground(QColor(_color("action")))
                    selection.format.setForeground(QColor(_color("on_action")))
                    selections.append(selection)
                    cursor = browser.document().find(term, cursor)
        seek_block = None
        if self.seek_index is not None and self.seek_index // self.BLOCK_SIZE == number:
            seek_block = self.seek_index % self.BLOCK_SIZE
        browser.decorate(seek_block, selections)
