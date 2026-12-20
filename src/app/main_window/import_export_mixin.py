"""MainWindow export, upload and diarization methods, moved verbatim from src/app/window.py (BU273)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QApplication, QComboBox, QCheckBox, QFileDialog,
)
from PySide6.QtCore import (
    QTimer, Slot, QStandardPaths, QMimeData,
)
from copy import copy
import os
from datetime import datetime
from pathlib import Path
from .. import theme
from ... import model_manager
from ...audio.importer import SUPPORTED_EXTENSIONS as UPLOAD_AUDIO_EXTENSIONS
from ...audio.session_audio import AUDIO_REMOVED
from ..session import Session
from ...config import SESSION
from ...export import exporter
from ..window import logger

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QMenu = WindowName("QMenu")
QDialog = WindowName("QDialog")


class ImportExportMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    _DIARIZATION_POPUP_QSS = f"""
        QMessageBox {{ background: {_C.BLUE_750_A}; }}
        QMessageBox QLabel {{
            color: {_C.AMBER_150_C}; font-family: "Courier New"; font-size: 10pt;
        }}
        QMessageBox QPushButton {{
            color: {_C.AMBER_150_C}; background: transparent; border: 2px solid {_C.BLUE_500_A};
            border-radius: 5px; padding: 0px 16px; min-height: 28px;
            font-family: "Courier New"; font-size: 9.5pt; font-weight: 700;
        }}
        QMessageBox QPushButton:hover {{ background: {_C.BLUE_600_A}; }}
        QMessageBox QPushButton#DiarizationPrimary {{
            color: {_C.BLUE_850_A}; background: {_C.ORANGE_500}; border: 2px solid {_C.ORANGE_350};
        }}
        QMessageBox QPushButton#DiarizationPrimary:hover {{ background: {_C.ORANGE_400}; }}
    """

    def _diarization_popup(self, parent, title: str, text: str, primary: str):
        """A small confirm pop-up: ``primary`` (default) and Cancel.
        Returns (box, primary button)."""
        box = QMessageBox(parent or self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setIcon(QMessageBox.NoIcon)
        button = box.addButton(primary, QMessageBox.AcceptRole)
        button.setObjectName("DiarizationPrimary")
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(button)
        if theme.is_pixel():  # Boring Corporate styles message boxes app-wide
            box.setStyleSheet(self._DIARIZATION_POPUP_QSS)
        return box, button

    def _ask_diarization(self, parent, title: str, text: str, primary: str) -> bool:
        box, button = self._diarization_popup(parent, title, text, primary)
        box.exec()
        return box.clickedButton() is button

    def _export_session(self, session, parent):
        options = self._choose_export_options(parent)
        if options is None:
            return
        format_key, selected = options
        target = None
        if format_key != "clipboard":
            date = datetime.fromtimestamp(session["start_time"]).date().isoformat()
            stem = exporter.filename_stem(self._export_pattern(), session["name"], date, session["id"])
            target = self._choose_export_file(parent, stem, format_key)
            if not target:
                return

        def export():
            model = exporter.load_session(self.session_manager.db, session["id"], selected)
            if format_key == "clipboard":
                return exporter.clipboard_content(model)
            exporter.write_session(model, target, format_key)

        self._submit_export(export, target)

    def _choose_export_options(self, parent, folder=False):
        dialog = QDialog(parent)
        dialog.setWindowTitle("Export Folder" if folder else "Export Session")
        layout = QVBoxLayout(dialog)
        formats = QComboBox(dialog)
        if folder:
            layout.addWidget(QLabel("Save sessions as Markdown in a ZIP archive."))
        else:
            layout.addWidget(QLabel("Format"))
            for key, label in exporter.FORMATS.items():
                formats.addItem(label, key)
            index = formats.findData(self._get_preference("export_format", "md"))
            formats.setCurrentIndex(max(0, index))
            layout.addWidget(formats)
        layout.addWidget(QLabel("Include"))
        defaults = self._get_preference("export_sections", exporter.DEFAULT_SECTIONS)
        checks = {}
        for key, label in exporter.SECTIONS.items():
            check = QCheckBox(label, dialog)
            check.setChecked(key in defaults)
            layout.addWidget(check)
            checks[key] = check
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel", dialog)
        proceed = QPushButton(dialog)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(proceed)
        layout.addLayout(buttons)

        def update():
            copy = formats.currentData() == "clipboard"
            proceed.setText("Copy" if copy else "Choose file…")
            proceed.setEnabled(any(check.isChecked() for check in checks.values()))

        formats.currentIndexChanged.connect(update)
        for check in checks.values():
            check.toggled.connect(update)
        update()
        cancel.clicked.connect(dialog.reject)
        proceed.clicked.connect(dialog.accept)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return formats.currentData(), tuple(key for key, check in checks.items() if check.isChecked())

    def _export_pattern(self):
        pattern = self._get_preference("export_pattern", exporter.DEFAULT_PATTERN)
        try:
            exporter.filename_stem(pattern, "Session", "2000-01-01", 1)
        except ValueError:
            return exporter.DEFAULT_PATTERN
        return pattern

    def _choose_export_file(self, parent, stem, extension):
        folder = self._get_preference("export_folder", "") or QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        if not folder or not Path(folder).is_dir():
            folder = str(Path.home())
        dialog = QFileDialog(parent, "Save Export", folder)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter(f"{exporter.FORMATS.get(extension, 'ZIP archive')} (*.{extension})")
        dialog.setDefaultSuffix(extension)
        dialog.selectFile(f"{stem}.{extension}")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.selectedFiles()[0]
        return None

    def _submit_export(self, work, target):
        self._on_status_update("Export queued…")

        def done(result, error):
            def apply():
                if error is not None:
                    logger.error("Export failed: %s", error)
                    message = (str(error) if isinstance(error, ValueError) else
                               "Could not finish exporting. Check the export folder and its "
                               "permissions, then try again.")
                    parent = QApplication.activeModalWidget() or self
                    self._on_status_update("Export failed", is_error=True)
                    QMessageBox.warning(parent, "Export", message)
                elif target is None:
                    plain, html = result
                    mime = QMimeData()
                    mime.setText(plain)
                    mime.setHtml(html)
                    QApplication.clipboard().setMimeData(mime)
                    self._on_status_update("Session copied to clipboard")
                else:
                    self._on_status_update(f"Export saved to {target}")

            self._post_to_ui(apply)

        self.session_manager.submit_job("export", work, done)

    def _add_diarization_action(self, menu: QMenu, session: dict, dialog, is_live: bool,
                                trans_ready: bool):
        """Enable / Cancel / Disable diarization, following the session's state."""
        session_id = session['id']
        status = session.get('diarization_status') or 'none'
        if self.session_manager.is_diarizing(session_id):
            menu.addAction("Cancel diarization", lambda: self._cancel_diarization(session_id))
            return
        if session.get('diarization_enabled') and status == 'ready':
            menu.addAction("Disable diarization",
                           lambda: self._disable_diarization(session_id, dialog))
            return
        label = "Enable diarization"
        if is_live:
            label += " (after recording stops)"
        elif not trans_ready:
            label += " (transcribe first)"
        elif status == 'failed':
            label += " (retry)"
        action = menu.addAction(label, lambda: self._enable_diarization(session, dialog))
        has_audio = is_live or self.session_manager.session_has_audio(session_id)
        action.setEnabled(is_live or (trans_ready and has_audio))  # BU182: live -> queued until stop
        if not has_audio:
            action.setToolTip(AUDIO_REMOVED)
            menu.setToolTipsVisible(True)
        elif status == 'failed':
            action.setToolTip(self.session_manager.diarization_error(session_id)
                              or "The last diarization did not finish")
            menu.setToolTipsVisible(True)

    def _enable_diarization(self, session: dict, dialog):
        session_id = session['id']
        if session.get('diarization_status') == 'ready':
            self.session_manager.enable_diarization(session_id)  # instant
            self._after_diarization_switch(session_id, dialog)
            return
        text = (f"Find who spoke when in '{session['name']}' and label its transcript by speaker?"
                "\n\nIt runs in the background and takes about 10-15 min per hour of audio.")
        if not model_manager.diarization_installed():
            text += "\n\nThe first run also downloads the speaker models (about 46 MB)."
        if not self._ask_diarization(dialog, "Enable Diarization", text, "Enable diarization"):
            return
        try:
            self.session_manager.start_diarization(session_id)
        except ValueError as e:
            QMessageBox.warning(dialog, "Diarization", str(e))
            return
        self._diarization_progress.setdefault(session_id, (0, "Queued…"))
        self._on_status_update(f"Diarizing '{session['name']}' in the background…")
        self._refresh_all_sessions_window(dialog)

    def _disable_diarization(self, session_id: int, dialog):
        if not self._ask_diarization(dialog, "Disable Diarization",
                                     "Use the original transcript, without speakers?",
                                     "Use original transcript"):
            return
        self.session_manager.disable_diarization(session_id)
        self._after_diarization_switch(session_id, dialog)

    def _cancel_diarization(self, session_id: int):
        if self.session_manager.cancel_diarization(session_id):
            percent = self._diarization_progress.get(session_id, (0, ''))[0]
            self._apply_diarization_progress(session_id, percent, "Cancelling…")

    def _after_diarization_switch(self, session_id: int, dialog=None):
        """The session now shows the other transcript: refresh what shows it."""
        if dialog is not None:
            self._refresh_all_sessions_window(dialog)
        if self._current_display_session_id() == session_id and self._live_session_state() is None:
            self._clear_transcription_view()
            self._load_transcripts_for_session(session_id)

    def _apply_diarization_card_state(self, card, session: dict):
        """Speakers chip and progress strip of one card, from the session row
        and the progress kept on this window."""
        session_id = session['id']
        running = self.session_manager.is_diarizing(session_id)
        error = None
        if session.get('diarization_status') == 'failed' and not running:
            error = self.session_manager.diarization_error(session_id) or ''
        on = session.get('diarization_enabled') and session.get('diarization_status') == 'ready'
        card.set_speakers(session.get('speaker_count', 0) if on else 0, error)
        progress = self._diarization_progress.get(session_id)
        if progress is None and running:
            progress = (0, "Queued…")
        if progress is not None:
            card.progress.set_progress(*progress, animate=False)

    def _diarization_card(self, session_id: int):
        explorer = getattr(self, 'sessions_explorer', None)
        if explorer is not None and explorer.isVisible():
            return explorer._card_for(session_id)
        dialog = self._all_sessions_dialog
        card_for = getattr(dialog, '_card_for', None) if dialog is not None else None
        return card_for(session_id) if card_for else None

    @Slot(int, int, str)
    def _apply_diarization_progress(self, session_id: int, percent: int, text: str):
        self._diarization_progress[session_id] = (percent, text)
        card = self._diarization_card(session_id)
        if card is not None:
            card.progress.set_progress(percent, text)

    @Slot(int, bool, object)
    def _apply_diarization_finished(self, session_id: int, ok: bool, error):
        """A run ended. On success the card's bar fills, holds, then the list
        reloads (see _on_diarization_strip_done); otherwise it reloads now."""
        card = self._diarization_card(session_id)
        if ok and card is not None:
            self._diarization_progress[session_id] = (100, "Done")
            card.progress.set_progress(100, "Done")
        else:
            self._diarization_progress.pop(session_id, None)
            if hasattr(self, 'sessions_explorer'):
                self.sessions_explorer.reload()
            if self._all_sessions_dialog is not None:
                self._refresh_all_sessions_window(self._all_sessions_dialog)
        if ok:
            self._on_status_update(f"Session {session_id}: speakers found")
            self._after_diarization_switch(session_id)
        elif error:
            self._on_status_update(f"Diarization of session {session_id} failed: {error}", is_error=True)
        else:
            self._on_status_update(f"Diarization of session {session_id} cancelled")

    def _on_diarization_strip_done(self, session_id: int):
        if self._diarization_progress.get(session_id, (0,))[0] >= 100:
            self._diarization_progress.pop(session_id, None)
            if hasattr(self, 'sessions_explorer'):
                QTimer.singleShot(0, self.sessions_explorer.reload)
            dialog = self._all_sessions_dialog
            if dialog is not None:
                QTimer.singleShot(0, lambda: self._refresh_all_sessions_window(dialog))

    def _upload_audio_from_all_sessions(self, dialog: QDialog):
        """Import a WAV / iPhone recording as a new session and transcribe it (BU104).

        Both decoding the file (PyAV, can take a while for a long recording)
        and transcribing it run on SessionManager's background job thread, so
        this dialog stays interactive throughout instead of freezing under a
        wait cursor. The new card is brought into view with a busy Transcript
        chip once the import completes; if transcription fails the session
        stays listed as "Needs transcript" so it can be retried from its
        "•••" menu.
        """
        start_dir = getattr(self, '_upload_audio_dir', None) or \
            QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        patterns = ' '.join(f'*{ext}' for ext in UPLOAD_AUDIO_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(
            dialog, "Upload Audio", start_dir,
            f"Audio recordings ({patterns});;All files (*)",
        )
        if not path:
            return
        self._upload_audio_dir = os.path.dirname(path)
        file_name = os.path.basename(path)

        self._on_status_update(f"Importing {file_name}…")

        def import_done(session, error):
            def apply():
                if error is not None:
                    logger.error(f"Failed to import audio {path}: {error}")
                    self._on_status_update(f"Could not import {file_name}: {error}", is_error=True)
                    QMessageBox.warning(dialog, "Upload Audio", f"Could not import {file_name}.\n\n{error}")
                    return
                self._refresh_session_completer()
                card = dialog._focus_session(session.id)
                if card is not None:
                    card.transcript_chip.set_state('busy', 'Transcribing')
                self._transcribe_uploaded_session(session, dialog)
            self._post_to_ui(apply)

        self.session_manager.submit_job(
            f'import {file_name}',
            lambda: self.session_manager.import_audio_file(path),
            import_done,
        )

    def _summarize_uploaded_session(self, session: Session, dialog: QDialog):
        """Summarize a just-imported transcript session (background job)."""
        self._on_status_update(f"Summarizing '{session.name}'…")

        def done(outcome, error):
            def apply():
                # Back to the stored state before the list reloads, so the card
                # lands on its real chips (Ready, or "Needs summary" on failure).
                dialog._clear_busy(session.id)
                dialog._busy_end()
                if error is not None:
                    logger.error(f"Failed to summarize uploaded session {session.id}: {error}")
                    self._on_status_update(f"Summary failed: {error}", is_error=True)
                    QMessageBox.warning(dialog, "Summary Failed", str(error))
                else:
                    self._on_status_update(f"Uploaded '{session.name}' summarized")
                self._refresh_all_sessions_window(dialog)
            self._post_to_ui(apply)

        self.session_manager.submit_job(
            f'summarize uploaded session {session.id}',
            lambda: self.session_manager.summarize_session(session.id),
            done,
        )

    def _transcribe_uploaded_session(self, session: Session, dialog: QDialog):
        """Transcribe a just-uploaded session and RAG-index it, then summarize it.

        The summary follows the same ``auto_summary_after_stop`` setting as a
        recorded session (BU152); when it is off, or transcription produced
        nothing, the session stays "Needs summary" / "Needs transcript".
        """
        self._on_status_update(f"Transcribing '{session.name}'…")

        def summarize_after():
            if not SESSION.get('auto_summary_after_stop', False):
                return
            dialog._mark_busy(session.id, 'summary_chip', 'Summarizing')
            dialog._busy_begin(f"Summarizing '{session.name}'…", 92)
            self._summarize_uploaded_session(session, dialog)

        self._run_transcription(
            session.id, dialog=dialog,
            on_done=lambda: self._refresh_all_sessions_window(dialog),
            on_transcribed=summarize_after,
        )
