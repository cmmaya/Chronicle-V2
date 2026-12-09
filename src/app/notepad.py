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
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea,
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
        self._inline_review = None

        self._autosave = QTimer(self, interval=self.AUTOSAVE_MS, singleShot=True)
        self._autosave.timeout.connect(self.flush)
        self._poll = QTimer(self, interval=40)
        self._poll.timeout.connect(self._collect_jobs)
        self.editor.document().contentsChange.connect(self._on_contents_change)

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
        self._dismiss_inline_review()
        if compact and self._review_dialog is not None:
            self._review_dialog.reject()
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
        enabled = self.session_id is not None and self._enhance_job is None
        text = "Enhance notes"
        if self._compact:
            enabled = (enabled and self._has_transcript and not self._loading
                       and self._inline_review is None)
            text = ("Enhancing…" if self._enhance_job is not None else
                    "Retry" if self._enhance_failed else "Enhance")
        self.enhance_button.setText(text)
        self.enhance_button.setEnabled(enabled)
        grabbing = self._grabber is not None
        self.screenshot_button.setText(
            "Cancel" if grabbing else "Snap" if self._compact else "Screenshot")
        self.screenshot_button.setEnabled(grabbing or (
            self.session_id is not None and not self._loading and self._inline_review is None))

    def _dismiss_inline_review(self):
        if self._inline_review is not None:
            self._inline_review.reject()

    def _show_inline_review(self, blocks, session_id):
        review = EnhanceReviewDialog(blocks, self.db, session_id, self, compact=True)
        review.setWindowFlags(Qt.Widget)
        self._inline_review = review
        self.editor.hide()
        self.enhance_button.hide()
        self.layout().insertWidget(0, review, 1)
        review.accepted_blocks_ready.connect(
            lambda accepted: self.apply_enhancement(session_id, accepted))

        def finished(_result):
            self._inline_review = None
            self.layout().removeWidget(review)
            self.editor.show()
            self.enhance_button.show()
            self._refresh_enhance_button()
            review.deleteLater()

        review.finished.connect(finished)
        review.show()
        self._refresh_enhance_button()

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
        self._dismiss_inline_review()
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
        if session_id in self._drafts:
            self._load(self._drafts[session_id])
            return
        self._set_note_status("Loading notes…")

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

    # -- Enhance notes (BU192) -------------------------------------------------

    def _build_enhance_controls(self):
        self._enhance_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="enhance-notes")
        self._enhance_job = None
        self._undo_enhance = None
        self._review_dialog = None
        self.enhance_button = QPushButton("Enhance notes")
        self.enhance_button.setToolTip(
            "Fill gaps in your notes from the transcript. Your own words stay as you wrote them.")
        self.enhance_button.setEnabled(False)
        self.enhance_button.clicked.connect(lambda: self.enhance())
        self.undo_enhance_button = QPushButton("Undo enhance")
        self.undo_enhance_button.setToolTip("Remove the AI paragraphs you just added.")
        self.undo_enhance_button.hide()
        self.undo_enhance_button.clicked.connect(self.undo_enhance)
        self._enhance_poll = QTimer(self, interval=100)
        self._enhance_poll.timeout.connect(self._collect_enhance)

    def enhance(self, session_id=None, parent=None):
        """Ask the AI to expand the notes of ``session_id`` (default: the open
        session) off the UI thread, then show the review dialog."""
        session_id = self.session_id if session_id is None else session_id
        if session_id is None or self._enhance_job is not None:
            return False
        inline = self._compact and session_id == self.session_id
        if inline and not self.enhance_button.isEnabled():
            return False
        if self._compact and not inline and parent is None:
            return False
        live = session_id == self.session_id and not self._loading
        notes = self._editor_blocks() if live else None
        if live:
            self.flush()
        self._enhance_failed = False
        self._set_note_status("Enhancing notes… you can keep typing.")

        def run():
            try:
                prefs = enhance_preferences()
                return enhance.enhance_notes(
                    self.db, session_id, prefs["style"], prefs["template_id"],
                    prefs["language"], notes=notes)
            finally:
                self.db.release_thread_connection()

        self._enhance_job = (self._enhance_worker.submit(run), session_id, parent, inline)
        self._refresh_enhance_button()
        self._enhance_poll.start()
        return True

    def _collect_enhance(self):
        if self._enhance_job is None or not self._enhance_job[0].done():
            return
        future, session_id, parent, started_inline = self._enhance_job
        self._enhance_job = None
        self._enhance_poll.stop()
        self._refresh_enhance_button()
        inline = self._compact and session_id == self.session_id
        if not inline and (started_inline or (self._compact and parent is None)):
            return
        error = future.exception()
        if error is not None:
            if isinstance(error, enhance.EnhanceError):
                logger.info("Enhance notes stopped: %s", error)
            else:
                logger.warning("Enhance notes failed: %s", error)
                error = "Could not enhance notes. Check Settings → AI and try again."
            self._enhance_failed = inline
            if inline or not self._compact:
                self._set_note_status(str(error), error=True)
                self._refresh_enhance_button()
            if parent is not None and not inline:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.information(parent, "Enhance notes", str(error))
            return
        self._set_note_status("Review the suggested additions.")
        if inline:
            self._show_inline_review(future.result(), session_id)
            return
        dialog = EnhanceReviewDialog(future.result(), self.db, session_id, parent or self)
        dialog.accepted_blocks_ready.connect(
            lambda accepted: self.apply_enhancement(session_id, accepted))
        self._review_dialog = dialog
        dialog.open()

    def apply_enhancement(self, session_id, accepted):
        """Add accepted AI paragraphs to the notes; the user's blocks are kept as is."""
        if not accepted:
            self._set_note_status("No additions were accepted. Your notes are unchanged.")
            return
        if session_id == self.session_id and not self._loading:
            blocks, added = enhance.merge_accepted(self._editor_blocks(), accepted)
            self._load(blocks)
            self._dirty = True
            self.flush()
            self._undo_enhance = (session_id, {b["block_id"]: b["text"]
                                               for b in blocks if b["block_id"] in added})
            self.undo_enhance_button.show()
            self._set_note_status(f"Added {len(added)} paragraph(s) from the transcript.")
            return

        def save():
            blocks, _added = enhance.merge_accepted(self.db.get_session_notes(session_id), accepted)
            self.db.save_session_notes(session_id, blocks)

        def saved(_result, error):
            self.status.setText("Could not save enhanced notes. Try again." if error
                                else "Enhanced notes saved to that session.")

        self.flush()
        self._submit(save, (), saved)

    def undo_enhance(self):
        if not self._undo_enhance or self._undo_enhance[0] != self.session_id or self._loading:
            return
        added = self._undo_enhance[1]
        self._undo_enhance = None
        self.undo_enhance_button.hide()
        self._load(enhance.remove_added(self._editor_blocks(), added))
        self._dirty = True
        self.flush()
        self._set_note_status("Removed the added paragraphs. Your notes are as before.")


class EnhanceReviewDialog(QDialog):
    """User words in normal text, AI additions softer with their transcript time."""

    accepted_blocks_ready = Signal(list)

    def __init__(self, blocks, db, session_id, parent=None, *, compact=False):
        super().__init__(parent)
        from .settings_dialog import MUTED

        self.setWindowTitle("Enhanced notes")
        self.resize(560, 520)
        self.blocks = blocks
        self._db = db
        self._session_id = session_id
        self.checks = []
        content = QWidget()
        rows = QVBoxLayout(content)
        for block in blocks:
            if block["kind"] == "user":
                label = QLabel(block["text"])
                label.setTextFormat(Qt.PlainText)
                label.setWordWrap(True)
                rows.addWidget(label)
                continue
            row = QHBoxLayout()
            check = QCheckBox()
            check.setChecked(True)
            check.setToolTip("Keep this paragraph")
            check.setAccessibleName("Keep AI paragraph")
            self.checks.append((check, block))
            text = QLabel(block["text"])
            text.setTextFormat(Qt.PlainText)
            text.setWordWrap(True)
            text.setStyleSheet(f"color: {MUTED}; font-style: italic;")
            link = QPushButton(block["time"])
            link.setFlat(True)
            link.setCursor(Qt.PointingHandCursor)
            link.setToolTip("Show the transcript this came from")
            link.clicked.connect(lambda _=False, b=block, w=link: self._show_source(b, w))
            row.addWidget(check, 0, Qt.AlignTop)
            row.addWidget(text, 1)
            row.addWidget(link, 0, Qt.AlignTop)
            rows.addLayout(row)
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        hint = QLabel("Your notes are in normal text. Suggested additions are in italics with the "
                      "transcript time they came from; untick any you don't want.")
        if compact:
            hint.setText("Select the suggested additions to keep.")
        hint.setWordWrap(True)
        buttons = QHBoxLayout()
        discard = QPushButton("Discard")
        discard.setToolTip("Close without changing your notes.")
        discard.clicked.connect(self.reject)
        selected = QPushButton("Accept selected")
        selected.clicked.connect(lambda: self._finish(False))
        accept_all = QPushButton("Accept all")
        accept_all.setDefault(True)
        accept_all.clicked.connect(lambda: self._finish(True))
        buttons.addStretch(1)
        for button in (discard, selected, accept_all):
            if compact:
                button.setObjectName("CompanionNotesAction")
            buttons.addWidget(button)
        layout = QVBoxLayout(self)
        if compact:
            layout.setContentsMargins(0, 6, 0, 0)

        layout.addWidget(hint)
        layout.addWidget(scroll, 1)
        layout.addLayout(buttons)

    def selected_blocks(self, all_blocks=False):
        return [block for check, block in self.checks if all_blocks or check.isChecked()]

    def _finish(self, all_blocks):
        self.accepted_blocks_ready.emit(self.selected_blocks(all_blocks))
        self.accept()

    def _show_source(self, block, widget):
        try:
            excerpt = " ".join(self._db.get_transcript_near_note(
                self._session_id, block["timestamp"]))[:650]
        except Exception:
            excerpt = ""
        QToolTip.showText(widget.mapToGlobal(widget.rect().bottomLeft()),
                          f"<b>{block['time']}</b><br>{escape(excerpt or 'No transcript here.')}",
                          widget)


def _read_preferences():
    import json

    from .. import paths

    try:
        loaded = json.loads(paths.preferences_path().read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def enhance_preferences():
    prefs = _read_preferences()
    return {"style": prefs.get("enhance_style", "concise"),
            "template_id": prefs.get("enhance_template_id"),
            "language": prefs.get("enhance_language", "")}


def add_enhance_settings(layout, window, card_class, db):
    """Settings → General cards for Enhance notes (BU192)."""
    prefs = enhance_preferences()
    style = QComboBox()
    for label, value in enhance.STYLES:
        style.addItem(label, value)
    template = QComboBox()
    template.addItem("Session's summary template", 0)
    try:
        for record in db.list_templates():
            template.addItem(record["name"], record["id"])
    except Exception:
        logger.exception("Could not list templates for Enhance notes")
    language = QComboBox()
    for value in enhance.LANGUAGES:
        language.addItem(value or "Same as my notes", value)
    for control, key, current, title, detail in (
        (style, "enhance_style", prefs["style"], "Enhancement style",
         "Concise adds only what your notes miss; Detailed adds full explanations."),
        (template, "enhance_template_id", prefs["template_id"] or 0, "Enhancement template",
         "Which template's sections to cover when filling gaps in your notes."),
        (language, "enhance_language", prefs["language"], "Enhancement language",
         "The language of the paragraphs the AI adds to your notes."),
    ):
        control.setCurrentIndex(max(0, control.findData(current)))
        control.currentIndexChanged.connect(
            lambda _i, c=control, k=key: window._set_preference(k, c.currentData() or None
                                                                if k == "enhance_template_id"
                                                                else c.currentData()))
        control.setAccessibleName(title)
        layout.addWidget(card_class(title, detail, control))
