"""MainWindow recording controls and live status methods, moved verbatim from src/app/window.py (BU273)."""
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Slot
from typing import Optional, Callable
import hashlib
from datetime import datetime
from ..start_session_popover import StartSessionPopover, default_session_name
from ..settings_dialog import interface_text
from ..session import Session
from ..session_manager import PROCESSING_LIGHT, default_processing_mode
from ..main_window.sidebar import folder_label
from ..main_window.records import TranscriptRecord
from ..window import logger

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")


class CaptureMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    @staticmethod
    def _mark_suggested_voices(session_id, transcripts) -> None:
        """BU197: unnamed speakers whose voice matches a remembered person show
        that name followed by "(suggested)"."""
        from ...diarization import voiceprints
        try:
            if not (voiceprints.preferences()[0] and any(r.get('speaker') for r in transcripts)):
                return
            suggestions = voiceprints.VoiceStore().suggestions(session_id)
        except Exception:
            logger.exception("Could not read voice suggestions")
            return
        for row in transcripts:
            name = suggestions.get(row.get('speaker'))
            if name and not row.get('speaker_name'):
                row['speaker_name'] = name + voiceprints.SUGGESTED_SUFFIX

    def _default_microphone_name(self, session_id: int):
        name = self._get_preference("speaker_display_name", "").strip()
        if name:
            db = self.session_manager.db
            self._queue_speaker_name_change(
                session_id, lambda: db.default_microphone_speaker(session_id, name))

    def _on_status_update(self, message: str, is_error: bool = False):
        """Status-update entry point passed to SessionManager as its
        status_callback, and called directly all over this file.

        SessionManager now fires this from its live-transcription worker and
        job threads (not just the UI thread), so it does nothing but emit a
        signal; Qt.QueuedConnection marshals the call onto the UI thread
        before _apply_status_update touches any widget - including when this
        is called from the UI thread itself, so every caller keeps working
        unchanged.
        """
        self._status_ready.emit(message, is_error)

    @Slot(str, bool)
    def _apply_status_update(self, message: str, is_error: bool = False):
        """Actually update the status bar / app log. UI thread only."""
        logger.debug(f"Status update: {message}")
        self.status_label.setText(message)
        self.status_bar.showMessage(message)

        if is_error:
            self.status_label.setStyleSheet("color: red;")
        else:
            self.status_label.setStyleSheet("")

        # Also show in app logs widget
        self._add_app_log(message, is_error)

    def _on_session_finalized(self, session_id: int, outcome: dict):
        """SessionManager callback (background job thread) fired once a
        stopped session's transcribe/index/summarize pass has finished.
        Only emits - see _on_status_update for why."""
        self._session_finalized_ready.emit(session_id, outcome)

    @Slot(int, object)
    def _apply_session_finalized(self, session_id: int, outcome: dict):
        """Report a background finalize's outcome and refresh anything that
        shows session status. UI thread only."""
        self._finalizing_session_ids.discard(session_id)
        self._update_cloud_transcription_indicator()
        outcome = outcome or {}
        error = outcome.get('error')
        if error:
            self._on_status_update(
                f"Finishing session {session_id} failed: {error}", is_error=True
            )
        else:
            bits = []
            if outcome.get('transcribed'):
                bits.append(f"{outcome['transcribed']} chunk(s) transcribed")
            if outcome.get('summarized'):
                bits.append('summary generated')
            detail = ', '.join(bits) if bits else 'already up to date'
            self._on_status_update(f"Session {session_id} finalized ({detail})")
            if outcome.get('processing_mode') == PROCESSING_LIGHT:
                self._notify_transcript_ready(session_id)

        self._refresh_session_completer()
        self._update_summary_icon_state()
        # An open All Sessions window won't otherwise notice a background
        # finalize completing (it only reloads on its own actions / the
        # 600ms live-indicator tick), so refresh it here too.
        if hasattr(self, 'sessions_explorer'):
            self.sessions_explorer.reload()
        if self._all_sessions_dialog is not None:
            self._refresh_all_sessions_window(self._all_sessions_dialog)

    def _post_to_ui(self, fn: Callable[[], None]) -> None:
        """Schedule ``fn()`` to run on the UI thread.

        A SessionManager.submit_job() completion callback runs on its
        background job thread; wrap any UI-touching code in it with this
        (rather than calling it directly) before it reaches a widget.
        Safe to call from the UI thread too - it just adds one queued event.
        """
        self._ui_callback_ready.emit(fn)

    @Slot(object)
    def _run_ui_callback(self, fn: Callable[[], None]) -> None:
        fn()

    def _current_display_session_id(self) -> Optional[int]:
        """Id of the session whose transcript stream is on screen right now
        (selected session first, else the one actively recording), or None."""
        if self._selected_session_id is not None:
            return self._selected_session_id
        if self.session_manager:
            active_session = self.session_manager.get_active_session()
            if active_session:
                return active_session.id
        return None

    @Slot(str, str, str, str)
    def _append_transcription(self, text: str, source: str, timestamp_start: str, timestamp_end: str):
        """Append a transcription chunk to the display.

        Connected to `_live_transcription_ready` with Qt.QueuedConnection, so
        this always runs on the UI thread even though the signal is emitted
        from the audio/transcription thread.

        Args:
            text: The transcribed text
            source: 'mic' or 'system'
            timestamp_start: ISO-format start timestamp of the chunk, if known
            timestamp_end: ISO-format end timestamp of the chunk, if known
        """
        if self._displaying_inserted_transcript:
            return

        def _parse(value: str):
            if not value:
                return None
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None

        start_dt = _parse(timestamp_start)
        end_dt = _parse(timestamp_end) or start_dt
        time_str = start_dt.strftime('%H:%M:%S') if start_dt else ''

        source_label = 'Mic' if source == 'mic' else 'System'
        display_text = f"[{time_str}] {source_label}: {text}" if time_str else f"{source_label}: {text}"

        record = TranscriptRecord(
            text=text,
            source=source,
            start_dt=start_dt,
            end_dt=end_dt,
            transcript_id=None,
            display_text=display_text,
        )
        self._transcript_records.append(record)

        # Use the grouped chat-like view method
        self.add_transcription_to_view(text, source, time_str, start_dt=start_dt, end_dt=end_dt)

    def _update_ui_state(self):
        """Update UI based on current session state."""
        if self.session_manager is None:
            return
            
        active_session = self.session_manager.get_active_session()
        
        if active_session and active_session.status == Session.STATUS_ACTIVE:
            self._is_recording = True
            self.session_name_input.setText(active_session.name)
            
            # Update play button to pause icon (single button toggle behavior)
            self.play_stop_button.setIcon(self._make_icon("icon_pause.svg"))
            self.play_stop_button.setText("⏸")
            self.play_stop_button.setToolTip("Pause Session")
            self.screenshot_icon_button.setEnabled(True)
            
        elif active_session and active_session.status == Session.STATUS_PAUSED:
            self._is_recording = False
            self.session_name_input.setText(active_session.name)
            
            # Update pause button to play icon (single button toggle behavior)
            self.play_stop_button.setIcon(self._make_icon("icon_play.svg"))
            self.play_stop_button.setText("▶")
            self.play_stop_button.setToolTip("Resume Session")
            self.screenshot_icon_button.setEnabled(True)
            
        elif active_session and active_session.status == Session.STATUS_PROCESSING:
            # Update icon row
            self.play_stop_button.setIcon(self._make_icon("icon_play.svg"))
            self.play_stop_button.setText("▶")
            self.play_stop_button.setToolTip(interface_text("Start Session"))
            self.screenshot_icon_button.setEnabled(False)
            
        else:
            # Enable View Screenshots button if there are past sessions
            sessions = self.session_manager.db.list_sessions()
            self._is_recording = False
            
            # Update icon row
            self.play_stop_button.setIcon(self._make_icon("icon_play.svg"))
            self.play_stop_button.setText("▶")
            self.play_stop_button.setToolTip(interface_text("Start Session"))
            self.screenshot_icon_button.setEnabled(False)
        
        # Update summary icon button based on selected session
        self._update_summary_icon_state()

        # BU118: the mute toggles follow the recorder, so they enable with
        # capture and come back unmuted for a new session.
        self._update_mute_controls()

        self._update_cloud_transcription_indicator()
        self._sync_notepad_session()
        self._sync_notes_shortcut(bool(active_session and active_session.status == Session.STATUS_ACTIVE))

        # BU110: the capture hotkey is held only while a session is live.
        self._sync_capture_hotkey(bool(
            active_session and active_session.status in (
                Session.STATUS_ACTIVE, Session.STATUS_PAUSED)
        ))
        self._refresh_recording_indicator()
        overview = getattr(self, 'session_overview', None)
        if overview is not None:
            overview.refresh_recording()
        self._sync_companion()  # BU223

    def _on_start_session(self, session_name: Optional[str] = None, documents=(), mode=None,
                          transcription_language=None, *, prepared_session_id=None):
        """Start a session, attaching ``documents`` (already extracted
        ``ExtractedDocument``s from the Start Session popover) in the
        popover's processing ``mode`` (BU180)."""
        try:
            session_name = (session_name or '').strip() or default_session_name()

            # Start session via manager (auto-starts recording)
            enable_live = self.live_transcription_action.isChecked() and mode != PROCESSING_LIGHT
            options = {} if prepared_session_id is None else {'prepared_session_id': prepared_session_id}
            self._cancel_session_playback()
            self.session_manager.start_session(session_name, auto_record=True, enable_live_transcription=enable_live,
                                               processing_mode=mode,
                                               transcription_language=transcription_language, **options)
            self._clear_transcription_view()
            
            # Update UI
            self._update_ui_state()

            active_session = self.session_manager.get_active_session()
            attached = self._attach_start_documents(active_session, documents)
            self._on_status_update(
                'Session recording started'
                + (f' · {attached} file{"s" if attached != 1 else ""} attached' if attached else ''))

            # Update scope to "Specific Session" with the newly started session
            if active_session:
                self._selected_session_id = active_session.id
                self.scope_combo.setCurrentIndex(0)  # "Specific Session"
                self.session_search_input.setText(active_session.name)
                self._search_input_shows_session = True
                self._update_scope_label()
                self._load_session_transcripts_for_current_session(allow_live=True)
            
            return active_session
        except Exception as e:
            self._on_status_update(f'Failed to start session: {str(e)}', is_error=True)
            QMessageBox.critical(self, 'Error', f'Failed to start session: {str(e)}')

    def _init_meeting_detector(self, banner_layout):
        """Offer to record when a call app starts using the microphone."""
        from ..meeting_detector import MeetingPrompt, MeetingWatcher
        # Floats in the window's bottom-right corner, outside any layout.
        self.meeting_prompt = MeetingPrompt(self)
        self.meeting_watcher = MeetingWatcher(self, self.meeting_prompt, parent=self)

    def _meeting_is_recording(self):
        return self._live_session_state() is not None

    def _meeting_event_title(self):
        item = self._running_calendar_item()
        return item.event.title if item else ''

    def _meeting_start(self, app):
        """Start recording a detected call, named after the running calendar event."""
        from ..meeting_detector import APP_NAMES
        if self._meeting_is_recording():
            return False
        item = self._running_calendar_item()
        if item is not None:
            from ..workspace.agenda import occurrence_for
            occurrence = occurrence_for(item)
            try:
                session_id = self.session_manager.db.prepare_calendar_session(
                    *occurrence.identity, occurrence.name, occurrence.description)
                return bool(self._start_calendar_recording(session_id))
            except Exception as error:  # noqa: BLE001
                self._on_status_update(f'Could not start the calendar session: {error}', is_error=True)
        name = APP_NAMES.get(app, app)
        name = 'Browser call' if app == 'browser' else f'{name} call'
        return self._on_start_session(
            name, mode=default_processing_mode(self._read_preferences()),
            transcription_language=self._get_preference('transcription_language')) is not None

    def _meeting_stop(self):
        if self._meeting_is_recording():
            self._on_stop_session()

    def _on_stop_session(self):
        """Handle stop session button click.

        Capture stops immediately. Transcribing whatever live transcription
        hadn't gotten to yet, RAG indexing, and the optional auto-summary all
        run on SessionManager's background job thread (background=True) so
        this never blocks the UI; _apply_session_finalized reports when it's
        done. auto_transcribe=True is now cheap even though it used to mean
        "re-transcribe everything": TranscriptionProcessor skips any chunk
        that already has a transcript row.
        """
        try:
            session = self.session_manager.stop_session(auto_transcribe=True, background=True)

            # Update UI via icon buttons
            self._update_ui_state()

            if session and self.session_manager.is_light_queued(session.id):
                self._on_status_update(  # BU180
                    f"Session '{session.name}' stopped. Light mode: it will be transcribed "
                    f"{self.session_manager.light_trigger_phrase()}.")
            elif session:
                self._finalizing_session_ids.add(session.id)
                self._on_status_update(f"Session '{session.name}' stopped. Finalizing…")

            # Reload sessions to show the new session
            self._refresh_session_completer()

        except Exception as e:
            self._on_status_update(f'Failed to stop session: {str(e)}', is_error=True)
            QMessageBox.critical(self, 'Error', f'Failed to stop session: {str(e)}')
            self._update_ui_state()

    def _on_pause_resume_session(self):
        """Handle pause/resume button click."""
        try:
            active_session = self.session_manager.get_active_session()
            if not active_session:
                return
            
            if active_session.status == Session.STATUS_ACTIVE:
                self.session_manager.pause_session()
                self._on_status_update('Session Paused')
            elif active_session.status == Session.STATUS_PAUSED:
                self.session_manager.resume_session()
                self._on_status_update('Session Resumed')
            
            # Update UI state
            self._update_ui_state()
            
            self._update_ui_state()
        except Exception as e:
            self._on_status_update(f'Failed to pause/resume: {str(e)}', is_error=True)

    def _finish_capture(self):
        """Bring back the viewers hidden for the snip and allow a new capture."""
        for viewer in self._viewers_hidden_for_capture:
            try:
                viewer.show()
            except RuntimeError:
                pass  # closed (and deleted) meanwhile
        self._viewers_hidden_for_capture = []
        self._capture_in_progress = False

    def _on_clipboard_changed(self):
        """Opt-in (SCREENSHOT["import_clipboard_snips"]): while a session is
        live, save an image put on the clipboard - e.g. by Win+Shift+S - as a
        session screenshot. One snip fires several notifications; repeats of
        the same image within a few seconds are ignored."""
        if self._live_session_state() is None or self._capture_in_progress:
            return
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData()
        if mime is None or not mime.hasImage():
            return
        image = clipboard.image()
        if image.isNull():
            return
        import hashlib
        thumb = image.scaled(64, 36).convertToFormat(image.Format.Format_RGB32)
        key = hashlib.md5(bytes(thumb.constBits())).hexdigest() + f"{image.width()}x{image.height()}"
        if self._clipboard_deduper.is_duplicate(key):
            return
        try:
            self.session_manager.import_clipboard_screenshot(image)
        except Exception as e:
            logger.error(f"Failed to import clipboard screenshot: {e}")
            self._on_status_update(f"Failed to import clipboard screenshot: {e}", is_error=True)
            return
        self._on_status_update("Screenshot imported from clipboard")
        self._notify_screenshot_added()

    def _on_play_stop_clicked(self):
        """Handle play/stop icon button click - toggles between start/pause/resume."""
        active_session = self.session_manager.get_active_session() if self.session_manager else None
        
        if active_session and active_session.status == Session.STATUS_ACTIVE:
            # Session is recording - pause it (toggle button to play)
            self.session_manager.pause_session()
            self._on_status_update('Session Paused')
            self._update_ui_state()
        elif active_session and active_session.status == Session.STATUS_PAUSED:
            # Session is paused - resume it (toggle button to pause)
            self.session_manager.resume_session()
            self._on_status_update('Session Resumed')
            self._update_ui_state()
        else:
            # No session running - name it and attach context first
            self._toggle_start_session_popover()

    def _toggle_start_session_popover(self):
        """Open the Start Session popover over the Start button, or close it."""
        popover = getattr(self, '_start_popover', None)
        if popover is not None:
            popover.dismiss()
            return
        popover = StartSessionPopover(
            self, self.play_stop_button, self._run_document_job,
            folders=[(f["id"], folder_label(f)) for f in self._list_folders()],
            folder_id=self._new_session_folder_id(),
            mode=default_processing_mode(self._read_preferences()),
            language=self._get_preference("transcription_language", "en"))
        # Remember the language picked here for the next session.
        popover.start_requested.connect(
            lambda *_args, p=popover: self._set_preference(
                "transcription_language", p.selected_language()))
        popover.start_requested.connect(
            lambda name, documents, mode: self._on_start_session(
                name, documents, mode, popover.selected_language()))
        # BU190: after the session exists, file it in the chosen folder.
        popover.start_requested.connect(
            lambda *_args, p=popover: self._file_new_session(p.selected_folder_id()))
        popover.closed.connect(lambda: setattr(self, '_start_popover', None))
        self._start_popover = popover
        popover.open()
