"""Timestamped Markdown notes and their Specific Session prompt integration."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
import logging
import re
from time import time
from uuid import uuid4

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtGui import QFont, QSyntaxHighlighter, QTextBlockUserData, QTextCharFormat
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QToolTip, QVBoxLayout, QWidget

from ..assistant.service import AssistantAnswerService
from .global_hotkey import GlobalHotkey, _HotkeyEventFilter

logger = logging.getLogger(__name__)
DEFAULT_HOTKEY = "Ctrl+Shift+N"


class _MatchingHotkeyFilter(_HotkeyEventFilter):
    """Let the next native event filter see messages for other hotkeys."""

    def __init__(self, hotkey_id, callback):
        super().__init__(self._dispatch)
        self._callback = callback
        self._hotkey_id = hotkey_id
        self._matched = False

    def _dispatch(self, hotkey_id):
        if hotkey_id == self._hotkey_id:
            self._matched = True
            self._callback(hotkey_id)

    def nativeEventFilter(self, event_type, message):
        self._matched = False
        super().nativeEventFilter(event_type, message)
        return self._matched, 0


class SessionGlobalHotkey(GlobalHotkey):
    """Use an ID-aware filter when the window holds more than one hotkey."""

    def register(self, spec):
        registered = super().register(spec)
        if registered and not isinstance(self._filter, _MatchingHotkeyFilter):
            from PySide6.QtCore import QCoreApplication

            app = QCoreApplication.instance()
            app.removeNativeEventFilter(self._filter)
            original_callback = self._on_native_hotkey
            self._filter = _MatchingHotkeyFilter(self._hotkey_id, original_callback)
            app.installNativeEventFilter(self._filter)
        return registered


class NotesAssistantService(AssistantAnswerService):
    def _get_single_session_context(self, session_id, question, conversation_id=None):
        background, evidence, full_transcript = super()._get_single_session_context(
            session_id, question, conversation_id)
        try:
            notes = [row for row in self._db.get_session_notes(session_id) if row["text"].strip()]
            if not notes:
                return background, evidence, full_transcript
            if sum(len(row["text"]) for row in notes) > 6000:
                matches = self._db.search_rag_fts(
                    question, session_id=session_id, source_types=["user_note"], limit=12)
                notes = [
                    {"timestamp": row["timestamp"],
                     "text": row["content"].removeprefix("User note: ")}
                    for row in matches
                ] or notes[-12:]
            lines = []
            remaining = 6000
            for note in notes:
                timestamp = datetime.fromtimestamp(note["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
                line = f"[User note @ {timestamp}] {note['text']}"
                lines.append(line[:remaining])
                remaining -= len(lines[-1]) + 1
                if remaining <= 0:
                    break
            evidence = "\n\n".join(part for part in (evidence, "\n".join(lines)) if part)
        except Exception:
            logger.exception("Could not load user notes for session %s", session_id)
        return background, evidence, full_transcript


class _NoteAnchor(QTextBlockUserData):
    def __init__(self, timestamp, block_id=None):
        super().__init__()
        self.timestamp = timestamp
        self.block_id = block_id or uuid4().hex


class _MarkdownHighlight(QSyntaxHighlighter):
    _bold = re.compile(r"\*\*.+?\*\*|__.+?__")
    _marker = re.compile(r"^\s*(?:[-+*]\s+(?:\[[ xX]\]\s+)?|\d+\.\s+)")

    def highlightBlock(self, text):
        emphasis = QTextCharFormat()
        emphasis.setFontWeight(QFont.Weight.Bold)
        if re.match(r"^#{1,6}\s", text):
            self.setFormat(0, self.currentBlock().length() - 1, emphasis)
        for pattern in (self._bold, self._marker):
            for match in pattern.finditer(text):
                # Qt text offsets count UTF-16 code units.
                start = len(text[:match.start()].encode("utf-16-le")) // 2
                length = len(match.group().encode("utf-16-le")) // 2
                self.setFormat(start, length, emphasis)


class _NoteEditor(QPlainTextEdit):
    def __init__(self, notepad):
        super().__init__(notepad)
        self.notepad = notepad
        self.setAccessibleName("Session notes")
        self.setPlaceholderText("Type Markdown notes…  # Heading, **bold**, - bullet, - [ ] task")
        self._highlight = _MarkdownHighlight(self.document())

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip and self.notepad.timestamps:
            block = self.cursorForPosition(event.pos()).block()
            anchor = block.userData()
            if anchor and block.text().strip():
                self.notepad.show_note_tooltip(anchor.timestamp, event.globalPos())
                return True
        return super().viewportEvent(event)


class SessionNotepad(QWidget):
    """A single editor shared by the tab, side panel and detached window."""

    AUTOSAVE_MS = 750

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.session_id = None
        self.timestamps = True
        self._loading = False
        self._dirty = False
        self._drafts = {}
        self._saving = set()
        self._jobs = []
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="session-notes")
        self._hover_key = None
        self._hover_point = None
        self._closing = None
        self._load_request = None
        self._focus_when_loaded = False

        self.editor = _NoteEditor(self)
        self.editor.setEnabled(False)
        self.status = QLabel("Choose a session to take notes.")
        self.status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.editor, 1)

        self._autosave = QTimer(self, interval=self.AUTOSAVE_MS, singleShot=True)
        self._autosave.timeout.connect(self.flush)
        self._poll = QTimer(self, interval=40)
        self._poll.timeout.connect(self._collect_jobs)
        self.editor.document().contentsChange.connect(self._on_contents_change)

    def set_font_size(self, size):
        self.editor.setStyleSheet(f"QPlainTextEdit {{ font-size: {size}pt; }}")

    def _submit(self, action, args, completed):
        def run():
            try:
                return action(*args)
            finally:
                self.db.release_thread_connection()

        self._jobs.append((self._worker.submit(run), completed))
        self._poll.start()

    def _collect_jobs(self):
        while self._jobs and self._jobs[0][0].done():
            future, completed = self._jobs.pop(0)
            error = future.exception()
            if error is not None:
                logger.warning("Session notepad database operation failed: %s", error)
            completed(None if error else future.result(), error)
        if not self._jobs:
            self._poll.stop()
        if self._closing and not self._jobs:
            close, self._closing = self._closing, None
            self.editor.setEnabled(self.session_id is not None and not self._loading)
            if not self._drafts:
                QTimer.singleShot(0, close)

    def set_session(self, session_id):
        if session_id == self.session_id:
            return
        self.flush()
        self.session_id = session_id
        request = self._load_request = object()
        self._hover_key = None
        self._focus_when_loaded = False
        self._loading = True
        self.editor.clear()
        self.editor.setEnabled(False)
        if session_id is None:
            self._loading = False
            self.status.setText("Choose a session to take notes.")
            return
        if session_id in self._drafts:
            self._load(self._drafts[session_id])
            return
        self.status.setText("Loading notes…")

        def loaded(rows, error):
            if request is not self._load_request:
                return
            if error:
                self.status.setText("Could not load notes. Switch sessions and try again.")
                return
            self._load(rows)

        self._submit(self.db.get_session_notes, (session_id,), loaded)

    def _load(self, rows):
        self.editor.setPlainText("\n".join(row["text"] for row in rows))
        block = self.editor.document().firstBlock()
        for row in rows:
            block.setUserData(_NoteAnchor(row["timestamp"], row["block_id"]))
            block = block.next()
        self._loading = False
        self.editor.setEnabled(True)
        self.status.setText("Notes save automatically.")
        if self._focus_when_loaded:
            self.focus_editor()

    def focus_editor(self):
        self._focus_when_loaded = self._loading
        if not self._loading:
            self.editor.setFocus(Qt.ShortcutFocusReason)

    def _on_contents_change(self, position, removed, added):
        if self._loading or self.session_id is None or not (removed or added):
            return
        document = self.editor.document()
        block = document.findBlock(position)
        end = position + added
        # Qt keeps the old block's user data on the first half of a split.
        # Inserting lines at its start moves the original text to the last half.
        if not removed and block.position() == position and block.userData() is not None:
            tail = document.findBlock(end)
            if tail.isValid() and tail != block:
                anchor = block.userData()
                tail.setUserData(_NoteAnchor(anchor.timestamp, anchor.block_id))
                block.setUserData(None)
        while block.isValid() and block.position() <= end:
            if block.text().strip() and (block.userData() is None or not block.userData().timestamp):
                block.setUserData(_NoteAnchor(int(time())))
            block = block.next()
        self._dirty = True
        # Start on the first edit so continuous typing also saves.
        if not self._autosave.isActive():
            self._autosave.start()

    def flush(self):
        self._autosave.stop()
        if self._dirty:
            blocks = []
            block = self.editor.document().firstBlock()
            while block.isValid():
                anchor = block.userData()
                if anchor is None:
                    anchor = _NoteAnchor(0)
                    block.setUserData(anchor)
                blocks.append(dict(block_id=anchor.block_id, text=block.text(),
                                   timestamp=anchor.timestamp))
                block = block.next()
            self._drafts[self.session_id] = blocks if any(b["text"] for b in blocks) else []
            self._dirty = False

        for session_id, blocks in self._drafts.items():
            if session_id in self._saving:
                continue
            self._saving.add(session_id)

            def saved(_result, error, sid=session_id, snapshot=blocks):
                self._saving.remove(sid)
                if error:
                    self.status.setText("Could not save notes. Check available disk space. Retrying…")
                    self._autosave.start()
                elif self._drafts[sid] is snapshot:
                    del self._drafts[sid]
                    if sid == self.session_id and not self._loading:
                        self.status.setText("Notes saved.")
                else:
                    self.flush()

            self._submit(self.db.save_session_notes, (session_id, blocks), saved)

    def prepare_close(self, close):
        """Defer closing until the worker has persisted the latest edits."""
        self.flush()
        if self._jobs:
            self._closing = close
            self.editor.setEnabled(False)
            return False
        self._worker.shutdown(wait=False)
        return True

    def show_note_tooltip(self, timestamp, point):
        key = self.session_id, timestamp
        self._hover_point = point
        if self._hover_key == key:
            return
        self._hover_key = key
        when = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
        QToolTip.showText(point, when, self.editor)

        def loaded(rows, error):
            if self._hover_key == key:
                self._hover_key = None
                if (self.timestamps and self.editor.isVisible() and not error
                        and QToolTip.isVisible()):
                    excerpt = " ".join(rows)[:650] or "No transcript near this note."
                    QToolTip.showText(self._hover_point, f"<b>{when}</b><br>{escape(excerpt)}",
                                      self.editor)

        self._submit(self.db.get_transcript_near_note, key, loaded)
