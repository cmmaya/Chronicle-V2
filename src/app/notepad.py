"""Timestamped Markdown notes and their Specific Session prompt integration."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
import logging
from time import time
from uuid import uuid4

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtGui import QTextBlockUserData
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton,
    QToolTip, QVBoxLayout, QWidget,
)

from ..assistant.service import AssistantAnswerService
from ..summarization import enhance
from .global_hotkey import GlobalHotkey, _HotkeyEventFilter
from .markdown_editor import MarkdownEditor, block_markdown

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


class _NoteEditor(MarkdownEditor):
    def __init__(self, notepad):
        super().__init__(notepad)
        self.notepad = notepad
        self.setAccessibleName("Session notes")
        self.setPlaceholderText("Type Markdown notes…  # Heading, **bold**, - bullet, - [ ] task")

    def keyPressEvent(self, event):
        # Ctrl + / Ctrl - change the text size (Ctrl = too, so no Shift is needed).
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = {Qt.Key.Key_Plus: 1, Qt.Key.Key_Equal: 1, Qt.Key.Key_Minus: -1}.get(event.key())
            if step is not None:
                self.notepad.step_font_size(step)
                event.accept()
                return
        super().keyPressEvent(event)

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
    # A screenshot was saved to a session's screenshots (session id).
    screenshot_saved = Signal(int)
    # Ctrl + / Ctrl - asked for a new text size (points); the host saves it.
    font_size_requested = Signal(int)
    MIN_FONT_SIZE = 8
    MAX_FONT_SIZE = 32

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
        self._compact = False
        self._has_transcript = False
        self._enhance_failed = False
        self._note_status_is_error = False

        self.editor = _NoteEditor(self)
        self.editor.setEnabled(False)
        self.status = QLabel("Choose a session to take notes.")
        self.status.setWordWrap(True)
        self._build_enhance_controls()
        self.editor.image_saver = self._save_pasted_image
        self.editor.structure_changed.connect(self._on_structure_changed)
        self.screenshot_button = QPushButton("Screenshot")
        self.screenshot_button.setToolTip(
            "Select part of the screen and put the picture in your notes. "
            "It is also saved with the session's screenshots.")
        self.screenshot_button.setAccessibleName("Add screenshot to notes")
        self.screenshot_button.setEnabled(False)
        self.screenshot_button.clicked.connect(self.capture_screenshot)
        self._grabber = None
        layout = QVBoxLayout(self)
        self._actions = QHBoxLayout()
        self._actions.addWidget(self.status, 1)
        self._actions.addStretch()
        self._actions.addWidget(self.screenshot_button)
        self._actions.addWidget(self.undo_enhance_button)
        self._actions.addWidget(self.enhance_button)
        layout.addLayout(self._actions)
        layout.addWidget(self.editor, 1)

        self._autosave = QTimer(self, interval=self.AUTOSAVE_MS, singleShot=True)
        self._autosave.timeout.connect(self.flush)
        self._poll = QTimer(self, interval=40)
        self._poll.timeout.connect(self._collect_jobs)
        self.editor.document().contentsChange.connect(self._on_contents_change)

    def link_peer(self, peer):
        """Keep two window editors coherent without changing their session scopes.

        Both database queues use the original editor's serial worker so an older
        save cannot finish after a newer one from the other window.
        """
        self._peer = peer
        peer._peer = self
        self._database_worker = peer._worker
        self.editor.textChanged.connect(self._publish_peer)
        peer.editor.textChanged.connect(peer._publish_peer)

    def _publish_peer(self):
        peer = getattr(self, '_peer', None)
        if (peer is None or self._loading or getattr(self, '_peer_updating', False)
                or self.session_id is None or peer.session_id != self.session_id):
            return
        blocks = self._editor_blocks()
        cursor = peer.editor.textCursor().position()
        scroll = peer.editor.verticalScrollBar().value()
        peer._peer_updating = True
        try:
            peer._load_request = object()  # ignore a superseded asynchronous read
            peer._load(blocks)
            restored = peer.editor.textCursor()
            restored.setPosition(min(cursor, peer.editor.document().characterCount() - 1))
            peer.editor.setTextCursor(restored)
            peer.editor.verticalScrollBar().setValue(scroll)
            peer._dirty = True
            if peer.session_id in peer._drafts:
                peer._drafts[peer.session_id] = blocks
            peer._autosave.start()
        finally:
            peer._peer_updating = False

    def set_font_size(self, size):
        size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, int(size)))
        self._font_size = size
        self.editor.setStyleSheet(f"QTextEdit {{ font-size: {size}pt; }}")

    def font_size(self):
        return getattr(self, "_font_size", 12)

    def step_font_size(self, step):
        """Grow or shrink the notes text by ``step`` points, within the limits."""
        size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, self.font_size() + step))
        if size == self.font_size():
            return False
        self.set_font_size(size)
        self.font_size_requested.emit(size)
        return True

    def set_compact(self, compact):
        """Rearrange the shared editor for its companion or main-window host."""
        if compact == self._compact:
            return
        self._compact = compact
        self._enhance_failed = False
        layout = self.layout()
        layout.removeItem(self._actions)
        layout.insertLayout(1 if compact else 0, self._actions)
        layout.setContentsMargins(*((0, 0, 0, 0) if compact else (-1, -1, -1, -1)))
        self.editor.setObjectName("CompanionNotesEditor" if compact else "")
        self.status.setObjectName("CompanionNotesStatus" if compact else "")
        for button in (self.enhance_button, self.undo_enhance_button, self.screenshot_button):
            button.setObjectName("CompanionNotesAction" if compact else "")
        self.editor.setPlaceholderText("Take notes…" if compact else "")
        self._actions.setStretch(1, int(compact and not self._note_status_is_error))
        self.status.setVisible(not compact or self._note_status_is_error)
        self._refresh_enhance_button()

    def set_transcript_available(self, available):
        self._has_transcript = available
        self._refresh_enhance_button()

    def _set_note_status(self, message, *, error=False):
        # ``error`` also means "show it in the compact companion", where the
        # status line is otherwise hidden.
        self._note_status_is_error = error
        self.status.setText(message)
        self._actions.setStretch(1, int(self._compact and not error))
        self.status.setVisible(not self._compact or error)

    def _refresh_enhance_button(self):
        enabled = (self.session_id is not None and self._enhance_job is None
                   and not self._loading)
        if self._compact:
            # Something to polish: notes typed, or transcript to write notes from.
            enabled = enabled and (self._has_transcript or not self.editor.document().isEmpty())
        text = ("Enhancing…" if self._enhance_job is not None else
                "Retry" if self._enhance_failed else
                "Enhance" if self._compact else "Enhance notes")
        self.enhance_button.setText(text)
        self.enhance_button.setEnabled(enabled)
        grabbing = self._grabber is not None
        self.screenshot_button.setText(
            "Cancel" if grabbing else "Snap" if self._compact else "Screenshot")
        self.screenshot_button.setEnabled(grabbing or (
            self.session_id is not None and not self._loading))

    def _submit(self, action, args, completed):
        def run():
            try:
                return action(*args)
            finally:
                self.db.release_thread_connection()

        worker = getattr(self, "_database_worker", self._worker)
        self._jobs.append((worker.submit(run), completed))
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
        self._enhance_failed = False
        self.session_id = session_id
        request = self._load_request = object()
        self._hover_key = None
        self._focus_when_loaded = False
        self._loading = True
        self._undo_enhance = None
        self.undo_enhance_button.hide()
        self._refresh_enhance_button()
        self.editor.clear()
        self.editor.setEnabled(False)
        if session_id is None:
            self._loading = False
            self._set_note_status("Choose a session to take notes.")
            return
        peer = getattr(self, '_peer', None)
        if peer is not None and peer.session_id == session_id and not peer._loading:
            self._load(peer._editor_blocks())
            self._check_undo_available(session_id)
            return
        if session_id in self._drafts:
            self._load(self._drafts[session_id])
            self._check_undo_available(session_id)
            return
        self._set_note_status("Loading notes…")
        self._check_undo_available(session_id)

        def loaded(rows, error):
            if request is not self._load_request:
                return
            if error:
                self._set_note_status("Could not load notes. Switch sessions and try again.", error=True)
                return
            self._load(rows)

        self._submit(self.db.get_session_notes, (session_id,), loaded)

    def _load(self, rows):
        self._loading = True
        self.editor.set_markdown([row["text"] for row in rows])
        block = self.editor.document().firstBlock()
        for row in rows:
            block.setUserData(_NoteAnchor(row["timestamp"], row["block_id"]))
            block = block.next()
        self._loading = False
        self.editor.setEnabled(True)
        self._set_note_status("Notes save automatically.")
        self._refresh_enhance_button()
        if self._focus_when_loaded:
            self.focus_editor()

    def focus_editor(self):
        self._focus_when_loaded = self._loading
        if not self._loading:
            self.editor.setFocus(Qt.ShortcutFocusReason)

    def _on_structure_changed(self):
        if self._loading or self.session_id is None:
            return
        self._dirty = True
        if not self._autosave.isActive():
            self._autosave.start()

    def _on_contents_change(self, position, removed, added):
        if (self._loading or self.editor.quiet or self.session_id is None
                or not (removed or added)):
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
        if self._compact and not self._has_transcript:
            self._refresh_enhance_button()
        # Start on the first edit so continuous typing also saves.
        if not self._autosave.isActive():
            self._autosave.start()

    def _editor_blocks(self):
        blocks = []
        block = self.editor.document().firstBlock()
        while block.isValid():
            anchor = block.userData()
            if anchor is None:
                anchor = _NoteAnchor(0)
                block.setUserData(anchor)
            blocks.append(dict(block_id=anchor.block_id, text=block_markdown(block),
                               timestamp=anchor.timestamp))
            block = block.next()
        return blocks

    def flush(self):
        self._autosave.stop()
        if self._dirty:
            blocks = self._editor_blocks()
            self._drafts[self.session_id] = blocks if any(b["text"] for b in blocks) else []
            self._dirty = False

        for session_id, blocks in self._drafts.items():
            if session_id in self._saving:
                continue
            self._saving.add(session_id)

            def saved(_result, error, sid=session_id, snapshot=blocks):
                self._saving.remove(sid)
                if error:
                    self._set_note_status("Could not save notes. Check available disk space. Retrying…",
                                          error=True)
                    self._autosave.start()
                elif self._drafts[sid] is snapshot:
                    del self._drafts[sid]
                    if sid == self.session_id and not self._loading:
                        if not self._enhance_failed:
                            self._set_note_status("Notes saved.")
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
        self._enhance_worker.shutdown(wait=False)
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

    # -- Screenshots in notes ---------------------------------------------------

    def _save_image(self, image, label):
        """Save ``image`` as a screenshot of the open session; return its path."""
        from .. import paths
        from ..screenshots.capture import ScreenshotCapture

        session_id = self.session_id
        folder = paths.sessions_dir() / f"session_{session_id:03d}"
        try:
            path = ScreenshotCapture(str(folder), self.db).import_image(
                image, session_name=label, session_id=session_id)
        except Exception as error:
            logger.warning("Could not save note screenshot: %s", error)
            self._set_note_status("Could not save the screenshot. Check free disk space.", error=True)
            return None
        self.screenshot_saved.emit(session_id)
        return path

    def _save_pasted_image(self, image):
        if self.session_id is None or self._loading:
            return None
        return self._save_image(image, "note")

    def capture_screenshot(self):
        """Let the user pick a screen region, then put it in the notes."""
        from ..screenshots.system_capture import RegionGrabber, is_wayland

        if self._grabber is not None:
            self._grabber.cancel()  # the button reads "Cancel" while picking
            return False
        if self.session_id is None or self._loading:
            return False
        window = self.window()
        grabber = self._grabber = RegionGrabber(self)
        session_id = self.session_id
        self._refresh_enhance_button()
        wayland = is_wayland()
        hidden = not wayland and window.isVisible()
        if wayland:
            self._set_note_status("Drag over the screen to pick an area. Esc cancels.", error=True)
        if hidden:
            # Fade the window out instead of hiding it: hiding the companion
            # would hand the shared editor back to the main window.
            window.setWindowOpacity(0.0)

        def done(image=None, error=""):
            if hidden:
                window.setWindowOpacity(1.0)
            window.raise_()
            window.activateWindow()
            self._grabber = None
            grabber.deleteLater()
            self._refresh_enhance_button()
            if wayland and not error:
                self._set_note_status("Notes save automatically.")
            if error:
                self._set_note_status(error, error=True)
            elif image is not None and session_id == self.session_id and not self._loading:
                path = self._save_image(image, "note")
                if path:
                    self.editor.insert_image_block(path)
                    self.focus_editor()

        grabber.captured.connect(lambda image: done(image))
        grabber.cancelled.connect(lambda: done())
        grabber.failed.connect(lambda message: done(error=message))
        QTimer.singleShot(200 if hidden else 0, grabber.start)
        return True

    # -- One-click Enhance (BU236) ---------------------------------------------

    def _build_enhance_controls(self):
        self._enhance_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="enhance-notes")
        self._enhance_job = None
        self._undo_enhance = None
        self.enhance_button = QPushButton("Enhance notes")
        self.enhance_button.setToolTip(
            "Polish your notes in one click: fix the writing, fill gaps from the transcript, "
            "answer instructions you wrote and title images. Undo brings your original back.")
        self.enhance_button.setEnabled(False)
        self.enhance_button.clicked.connect(lambda: self.enhance())
        self.undo_enhance_button = QPushButton("Undo enhance")
        self.undo_enhance_button.setToolTip("Bring back your notes exactly as they were before Enhance.")
        self.undo_enhance_button.hide()
        self.undo_enhance_button.clicked.connect(self.undo_enhance)
        self._enhance_poll = QTimer(self, interval=100)
        self._enhance_poll.timeout.connect(self._collect_enhance)

    def enhance(self):
        """Polish the open session's notes off the UI thread, then put them in place."""
        session_id = self.session_id
        if (session_id is None or self._enhance_job is not None or self._loading
                or not self.enhance_button.isEnabled()):
            return False
        self.flush()
        original = [block for block in self._editor_blocks() if block["text"].strip()]
        self._enhance_failed = False
        self.editor.setReadOnly(True)
        self._set_note_status("Polishing your notes…")

        def run():
            try:
                return enhance.enhance_notes(self.db, session_id, notes=original)
            finally:
                self.db.release_thread_connection()

        self._enhance_job = (self._enhance_worker.submit(run), session_id, original)
        self._refresh_enhance_button()
        self._enhance_poll.start()
        return True

    def _collect_enhance(self):
        if self._enhance_job is None or not self._enhance_job[0].done():
            return
        future, session_id, original = self._enhance_job
        self._enhance_job = None
        self._enhance_poll.stop()
        self.editor.setReadOnly(False)
        self._refresh_enhance_button()
        if session_id != self.session_id or self._loading:
            return  # the user moved on; that session's notes are untouched
        error = future.exception()
        if error is not None:
            if isinstance(error, enhance.EnhanceError):
                logger.info("Enhance notes stopped: %s", error)
            else:
                logger.warning("Enhance notes failed: %s", error)
                error = "Could not polish your notes. Check Settings → AI and try again."
            self._enhance_failed = True
            self._set_note_status(str(error), error=True)
            self._refresh_enhance_button()
            return
        polished = future.result()

        def backed_up(_result, error):
            if error:
                self._set_note_status("Could not keep a copy of your notes, so nothing was "
                                      "changed. Check free disk space.", error=True)
                return
            if session_id != self.session_id or self._loading:
                return
            self._load(polished)
            self._dirty = True
            self._publish_peer()
            self.flush()
            self._undo_enhance = (session_id, [b["text"] for b in polished])
            self.undo_enhance_button.show()
            self._set_note_status("Notes polished. Undo enhance restores your original.")

        self._submit(enhance.save_backup, (session_id, original, polished), backed_up)

    def _check_undo_available(self, session_id):
        def found(backup, error):
            if not error and backup and session_id == self.session_id:
                self._undo_enhance = (session_id, [b["text"] for b in backup.get("enhanced") or []])
                self.undo_enhance_button.show()

        self._submit(enhance.load_backup, (session_id,), found)

    def _confirm_undo(self):
        from PySide6.QtWidgets import QMessageBox

        return QMessageBox.question(
            self, "Undo enhance",
            "Your edits since Enhance will be lost. Restore the original notes?",
        ) == QMessageBox.StandardButton.Yes

    def undo_enhance(self):
        if not self._undo_enhance or self._undo_enhance[0] != self.session_id or self._loading:
            return
        session_id, enhanced = self._undo_enhance
        current = [b["text"] for b in self._editor_blocks() if b["text"].strip()]
        if current != enhanced and not self._confirm_undo():
            return

        def loaded(backup, error):
            if error or not backup:
                self._set_note_status("Could not find your original notes.", error=True)
                return
            if session_id != self.session_id or self._loading:
                return
            self._undo_enhance = None
            self.undo_enhance_button.hide()
            self._load(backup["original"])
            self._dirty = True
            self._publish_peer()
            self.flush()
            self._submit(enhance.clear_backup, (session_id,), lambda *_: None)
            self._set_note_status("Your original notes are back.")

        self._submit(enhance.load_backup, (session_id,), loaded)


