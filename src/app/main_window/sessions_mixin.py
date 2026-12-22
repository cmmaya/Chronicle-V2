"""MainWindow session list, scope and completer methods, moved verbatim from src/app/window.py (BU273)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import QTableWidgetItem, QComboBox
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QStandardItem
from typing import Optional, Callable
from itertools import islice
from datetime import datetime
from ...audio.session_audio import AUDIO_REMOVED
from ..window import logger

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QMenu = WindowName("QMenu")


class SessionsMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _load_past_sessions(self):
        """Load and display past sessions from the database."""
        try:
            sessions = self.session_manager.db.list_sessions()
            
            # Disconnect signal to prevent triggering during programmatic updates
            self.sessions_list.cellChanged.disconnect()
            
            self.sessions_list.setRowCount(len(sessions))
            
            for row, session in enumerate(sessions):
                trans_status = session.get('transcription_status', 'none')
                sum_status = session.get('summary_status', 'none')
                
                # FIX: Verify transcription status against actual transcripts in database
                # This corrects cases where transcription_status is 'none' but transcripts exist
                session_id = session['id']
                if trans_status == 'none':
                    actual_transcripts = self.session_manager.db.get_transcripts(session_id)
                    if actual_transcripts:
                        # Fix the inconsistent state in database
                        self.session_manager.db.update_session(session_id, transcription_status='transcribed')
                        trans_status = 'transcribed'
                
                # FIX: Verify summary status against actual summaries in database
                # This corrects cases where summary_status is 'none' but summaries exist
                if sum_status == 'none':
                    actual_summaries = self.session_manager.db.get_summaries(session_id)
                    if actual_summaries:
                        # Fix the inconsistent state in database
                        self.session_manager.db.update_session(session_id, summary_status='summarized')
                        sum_status = 'summarized'
                
                # Session name (editable)
                name_item = QTableWidgetItem(session['name'])
                name_item.setData(Qt.UserRole, session['id'])
                name_item.setFlags(name_item.flags() | Qt.ItemIsEditable)
                self.sessions_list.setItem(row, 0, name_item)
                
                # Transcription status (read-only)
                trans_item = QTableWidgetItem(trans_status)
                trans_item.setFlags(trans_item.flags() & ~Qt.ItemIsEditable)
                self.sessions_list.setItem(row, 1, trans_item)
                
                # Summary status (read-only)
                sum_item = QTableWidgetItem(sum_status)
                sum_item.setFlags(sum_item.flags() & ~Qt.ItemIsEditable)
                self.sessions_list.setItem(row, 2, sum_item)
                
                # Actions column with dropdown (only enabled when transcription_status is None or 'none')
                action_combo = QComboBox()
                action_combo.addItem("Select Action", "none")
                
                # Add transcribe option only if transcription status is None or 'none'
                if trans_status in (None, 'none'):
                    action_combo.addItem("Transcribe", "transcribe")
                    if not self.session_manager.session_has_audio(session_id):
                        item = action_combo.model().item(action_combo.count() - 1)
                        item.setEnabled(False)
                        item.setToolTip(AUDIO_REMOVED)
                
                # Add summarize option only if transcription is complete and summary is None or 'none'
                if trans_status == 'transcribed' and sum_status in (None, 'none'):
                    action_combo.addItem("Summarize", "summarize")
                
                # Add view summary option only if summary exists
                if sum_status == 'summarized':
                    action_combo.addItem("View Summary", "view_summary")
                
                # Set current index based on status
                if trans_status == 'transcribed' and sum_status == 'summarized':
                    action_combo.setCurrentIndex(0)  # Keep "Select Action" visible, show options on dropdown
                    action_combo.setEnabled(True)
                elif trans_status == 'transcribed' and sum_status in (None, 'none'):
                    # Has transcribe option at index 1, summarize at index 2
                    action_combo.setCurrentIndex(0)
                else:
                    action_combo.setCurrentIndex(0)
                
                action_combo.setProperty('session_id', session['id'])
                action_combo.currentIndexChanged.connect(lambda index, sid=session['id'], combo=action_combo: self._on_action_selected(sid, index, combo))
                self.sessions_list.setCellWidget(row, 3, action_combo)
            
            # Reconnect signal after loading
            self.sessions_list.cellChanged.connect(self._on_session_name_changed)
            
        except Exception as e:
            logger.warning(f"Failed to load past sessions: {str(e)}")

    def _on_session_name_changed(self, row, column):
        """Handle the renaming of a session."""
        if column != 0:
            return  # Only allow editing the name column
        
        try:
            item = self.sessions_list.item(row, 0)
            session_id = item.data(Qt.UserRole)
            new_name = item.text()
            
            if session_id is None:
                return
            
            # Update the database
            self.session_manager.db.update_session(session_id, name=new_name)
            
            logger.info(f"Renamed session {session_id} to '{new_name}'")
            
        except Exception as e:
            logger.error(f"Failed to rename session: {str(e)}")
            self._on_status_update(f"Error renaming session.", is_error=True)

    def _on_action_selected(self, session_id: int, index: int, combo: QComboBox):
        """Handle the action selection from the dropdown."""
        if index == 0:  # "Select Action" - do nothing
            return
        
        action = combo.currentData()
        
        if action == "transcribe":
            # Disable the combo to prevent multiple clicks
            combo.setEnabled(False)
            self._on_transcribe_clicked(session_id, combo)
        elif action == "summarize":
            # Disable the combo to prevent multiple clicks
            combo.setEnabled(False)
            self._on_summarize_clicked(session_id, combo)
        elif action == "view_summary":
            # Find the row for this session_id and show summary
            for r in range(self.sessions_list.rowCount()):
                item = self.sessions_list.item(r, 0)
                if item and item.data(Qt.UserRole) == session_id:
                    self._show_session_summary(r)
                    break

    def _on_transcribe_clicked(self, session_id: int, combo: QComboBox):
        """Handle the transcribe action for a session."""
        try:
            self._run_transcription(session_id, combo)
        except Exception as e:
            logger.error(f"Failed to start transcription: {str(e)}")
            self._on_status_update(f"Error: {str(e)}", is_error=True)
            # Reload to reset state
            self._refresh_session_completer()

    def _on_summarize_clicked(self, session_id: int, combo: QComboBox):
        """Handle the summarize action for a session."""
        try:
            self._run_summarization(session_id, combo)
        except Exception as e:
            logger.error(f"Failed to start summarization: {str(e)}")
            self._on_status_update(f"Error: {str(e)}", is_error=True)
            # Reload to reset state
            self._refresh_session_completer()

    def _run_summarization(self, session_id: int, combo: Optional[QComboBox] = None,
                           on_done: Optional[Callable[[], None]] = None):
        """Generate and store a summary, then re-index. Runs on
        SessionManager's background job thread and returns at once.

        Args:
            session_id: Session to summarize.
            combo: Unused; kept for callers still passing it.
            on_done: Called on the UI thread after the built-in status/dialog
                handling, whether the job succeeded or failed.
        """
        def done(result, error):
            def apply():
                if isinstance(error, ValueError) and 'transcript' in str(error).lower():
                    self._on_status_update('No transcript text found')
                    QMessageBox.warning(
                        self, 'No Transcripts', 'No transcripts available. Please transcribe first.'
                    )
                elif error is not None:
                    logger.error(f"Summarization failed: {error}")
                    self._on_status_update(f"Summarization failed: {error}", is_error=True)
                    QMessageBox.warning(self, 'Summarization Failed', str(error))
                else:
                    self._on_status_update('Summary generated')
                    self._update_summary_icon_state()
                self._refresh_session_completer()
                if on_done:
                    on_done()
            self._post_to_ui(apply)

        self.session_manager.submit_job(
            f'summarize session {session_id}',
            lambda: self.session_manager.summarize_session(session_id),
            done,
        )

    def _show_session_context_menu(self, position):
        """Show a context menu for the right-clicked session item."""
        # Get row from position
        row = self.sessions_list.row(self.sessions_list.itemAt(position))
        
        if row < 0:
            return
        
        menu = QMenu()
        view_summary_action = menu.addAction("View Summary")
        view_screenshots_action = menu.addAction("View Screenshots")
        menu.addSeparator()
        delete_action = menu.addAction("Delete Session")
        
        chosen_action = menu.exec(self.sessions_list.mapToGlobal(position))
        
        if chosen_action == view_summary_action:
            self._show_session_summary(row)
        elif chosen_action == view_screenshots_action:
            self._show_session_screenshots(row)
        elif chosen_action == delete_action:
            self._delete_session(row)

    def _delete_session(self, row):
        """Delete the selected session after confirmation."""
        try:
            session_id = self.sessions_list.item(row, 0).data(Qt.UserRole)
            session_name = self.sessions_list.item(row, 0).text()
            
            if session_id is None:
                return
            
            reply = QMessageBox.question(
                self,
                'Delete Session',
                f"Are you sure you want to permanently delete '{session_name}'?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                self._purge_session_data(session_id)
                self.sessions_list.removeRow(row)

                logger.info(f"Deleted session {session_id} ('{session_name}')")
                self._on_status_update(f"Session '{session_name}' deleted.")

        except Exception as e:
            logger.error(f"Failed to delete session: {str(e)}")
            self._on_status_update(f"Error deleting session: {str(e)}", is_error=True)

    def _purge_session_data(self, session_id: int) -> None:
        """Permanently remove a session: every DB row plus its on-disk folder.

        Covers transcripts, screenshots (rows + image files), summaries, the
        RAG index, the session-router profile, assistant chat history, and the
        audio recordings under ``sessions/session_XXX/``.
        """
        # Database rows (transactional).
        self.session_manager.db.purge_session(session_id)

        # On-disk assets: audio/, screenshots/, transcripts/ for this session.
        import shutil
        try:
            session_dir = self.session_manager._get_session_path(session_id)
            if session_dir.exists():
                shutil.rmtree(session_dir, ignore_errors=True)
        except Exception as e:
            logger.warning(f"Could not remove session folder for {session_id}: {e}")

    def _delete_session_by_id(self, session_id: int) -> bool:
        """Delete a session by its ID, including all of its data on disk and in
        the database. Returns True if the session was actually deleted.
        """
        try:
            # Get session name first
            sessions = self.session_manager.db.list_sessions()
            session_name = None
            for s in sessions:
                if s['id'] == session_id:
                    session_name = s['name']
                    break

            if session_name is None:
                return False

            reply = QMessageBox.question(
                self,
                'Delete Session',
                f"Permanently delete '{session_name}'?\n\n"
                "This removes its transcripts, summary, screenshots, audio "
                "recordings and search index. This cannot be undone.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )

            if reply == QMessageBox.Yes:
                self._purge_session_data(session_id)

                logger.info(f"Deleted session {session_id} ('{session_name}')")
                self._on_status_update(f"Session '{session_name}' deleted.")

                # Refresh completer
                self._refresh_session_completer()
                return True
            return False

        except Exception as e:
            logger.error(f"Failed to delete session: {str(e)}")
            self._on_status_update(f"Error deleting session: {str(e)}", is_error=True)
            QMessageBox.critical(self, 'Error', 'Could not delete the session from the database.')
            return False

    def _on_session_double_clicked(self, row, column):
        """Handle double-click on a session row to view summary."""
        self._show_session_summary(row)

    def _save_session_scope(self):
        """Remember the scope and the session in it (BU119).

        Called from `_update_scope_label`, which every path that changes the
        scope or the selection already funnels through - one save instead of
        eight. Writes only when the pair actually changed, because that label
        is refreshed far more often than the selection moves.
        """
        if getattr(self, '_restoring_session_scope', False):
            return
        if not hasattr(self, 'scope_combo'):
            return

        values = {
            'assistant_scope': ('any' if self.scope_combo.currentData() == 'folders'
                                else self.scope_combo.currentData()),
            'selected_session_id': self._selected_session_id,
        }
        if values == getattr(self, '_saved_session_scope', None):
            return
        self._saved_session_scope = values
        self._update_preferences(values)

    def _restore_session_scope(self):
        """Reopen on the session and scope the last run was left in (BU119).

        A stored session that has since been deleted is not an error the user
        can act on, so it falls back to Any Session with nothing selected.
        """
        prefs = self._read_preferences()
        scope = prefs.get('assistant_scope')
        self._refresh_folder_scope_items()
        if scope not in ('current', 'any'):
            scope = 'any'

        try:
            session_id = prefs.get('selected_session_id')
            session_id = int(session_id) if session_id is not None else None
        except (TypeError, ValueError):
            session_id = None

        session = None
        if session_id is not None and self.session_manager:
            try:
                session = self.session_manager.db.get_session(session_id)
            except Exception as e:
                logger.warning(f"Could not restore session {session_id}: {e}")
        if session is None:
            if session_id is not None:
                logger.info(f"Stored session {session_id} is gone; restoring Any Session")
            session_id = None
            if scope == 'current':
                scope = 'any'

        self._restoring_session_scope = True
        # _on_scope_changed skips its own reload while this is set, so the
        # transcripts are loaded once, below, whether or not changing the combo
        # fires the signal at all.
        self._clearing_scope = True
        try:
            self._selected_session_id = session_id
            index = self.scope_combo.findData(scope)
            if index >= 0:
                self.scope_combo.setCurrentIndex(index)
            if session is not None:
                self.session_search_input.setText(session['name'])
                self._search_input_shows_session = True
        finally:
            self._clearing_scope = False
            self._restoring_session_scope = False

        self._saved_session_scope = {
            'assistant_scope': scope,
            'selected_session_id': session_id,
        }

        if session_id is not None:
            self._clear_transcription_view()
            self._load_transcripts_for_session(session_id)
        self._update_scope_label()

    def _get_selected_session_id(self) -> Optional[int]:
        """Get the currently selected session ID from the sessions table.
        
        Returns the _selected_session_id if set, None otherwise.
        """
        return self._selected_session_id

    def _refresh_session_completer(self):
        """Cache session names and dates in descending timestamp order."""
        if not self.session_manager:
            return
        try:
            sessions = self.session_manager.db.list_sessions()
        except Exception:
            logger.exception("Failed to refresh session suggestions")
            return

        self._session_completer_map = {}
        for session in sorted(sessions, key=self._session_suggestion_sort_key, reverse=True):
            stamp = session.get("start_time")
            try:
                date = datetime.fromtimestamp(stamp).strftime("%b %d, %Y · %H:%M")
            except (TypeError, ValueError, OSError, OverflowError):
                date = ""
            self._session_completer_map[session["id"]] = (session.get("name") or "Unnamed", date)
        self._session_completer.popup().hide()

    @staticmethod
    def _session_suggestion_sort_key(session):
        stamp = session.get("start_time")
        return (stamp if isinstance(stamp, (int, float)) else float("-inf"), session["id"])

    def _show_session_suggestions(self, text):
        active = self.session_manager.get_active_session() if self.session_manager else None
        if active is not None and active.id not in self._session_completer_map:
            self._refresh_session_completer()
        query = text.strip().casefold()
        matches = (
            (session_id, name, date)
            for session_id, (name, date) in self._session_completer_map.items()
            if query in name.casefold()
        )
        model = self._session_completer_model
        model.clear()
        for session_id, name, date in (matches if query else islice(matches, 5)):
            item = QStandardItem(name)
            item.setData(session_id, Qt.UserRole)
            item.setData(date, Qt.UserRole + 1)
            item.setData(f"{name}, {date}" if date else name, Qt.AccessibleTextRole)
            item.setToolTip(f"{name}\n{date}" if date else name)
            model.appendRow(item)
        popup = self._session_completer.popup()
        if not model.rowCount():
            popup.hide()
            return
        field = self.session_search_input
        width = min(max(field.width(), 440), field.screen().availableGeometry().width())
        self._session_completer.complete(QRect(0, 0, width, field.height()))

    def _session_name_for_id(self, session_id) -> Optional[str]:
        """Return the display name for a session id, or None."""
        if session_id is None:
            return None
        try:
            for session in self.session_manager.db.list_sessions():
                if session.get('id') == session_id:
                    return session.get('name', 'Unnamed')
        except Exception as e:
            logger.error(f"Failed to look up session name: {e}")
        return None

    def _scope_marker_text(self, explicit_scope: str, session_id) -> str:
        """Short human label of the scope that produced an answer."""
        if explicit_scope == "current_session":
            name = self._session_name_for_id(session_id)
            return f"Specific Session — {name}" if name else "Specific Session"
        return "Any Session"

    def _scope_suffix(self) -> str:
        """Marker appended to an assistant answer bubble to show its scope."""
        marker = getattr(self, '_last_scope_marker', None)
        return f"\n\n— via {marker}" if marker else ""

    def _update_scope_label(self):
        """Update the scope mode indicator to reflect the active scope mode."""
        if not hasattr(self, '_scope_label'):
            return

        try:
            scope_value = self.scope_combo.currentData() if hasattr(self, 'scope_combo') else 'any'
            if scope_value == 'current':
                session_id = self._selected_session_id
                if session_id is None and self.session_manager:
                    active_session = self.session_manager.get_active_session()
                    session_id = active_session.id if active_session else None
                name = self._session_name_for_id(session_id)
                detail = name if name else "Any session"
                self._scope_label.setText(f"Scope: {detail}")
                self._scope_label.setStyleSheet(f"color: {_C.SKY_600_A}; font-weight: bold;")
                self._scope_label.setVisible(True)
            else:
                folder_ids = self._active_folder_scope()
                detail = self._folder_filter_text(folder_ids) if folder_ids else "Any session"
                self._scope_label.setText(f"Scope: {detail}")
                self._scope_label.setVisible(True)
            self._scope_label.setToolTip(self._scope_label.text())
            self._scope_label.setStyleSheet("font-size: 16px; font-weight: 600;")
            if hasattr(self, 'conversations_list'):
                self._load_past_conversations()
            self._save_session_scope()  # BU119
        except Exception as e:
            logger.error(f"Failed to update scope label: {e}")
            self._scope_label.setText("Scope: (error)")
            self._scope_label.setStyleSheet("color: gray; font-style: italic;")
            self._scope_label.setVisible(True)

        self._update_documents_chip()
        self._sync_notepad_session()
        self._sync_dock_session()

        # Also update summary icon state
        self._update_summary_icon_state()

    def _scoped_session_id(self) -> Optional[int]:
        """The session the chat is scoped to, or None under Any Session."""
        scope_value = self.scope_combo.currentData() if hasattr(self, 'scope_combo') else 'any'
        if scope_value != 'current':
            return None
        session_id = self._selected_session_id
        if session_id is None and self.session_manager:
            active_session = self.session_manager.get_active_session()
            session_id = active_session.id if active_session else None
        return session_id

    def _on_workspace_session_query_edited(self, text):
        self._search_input_shows_session = False
        if hasattr(self, "_workspace_session_date"):
            self._workspace_session_date.hide()
        self._show_session_suggestions(text)

    def _on_session_completer_selected(self, session_id):
        if session_id in self._session_completer_map:
            name, _date = self._session_completer_map[session_id]
            self._select_session_by_id(session_id, display_name=name)

    def _select_session_by_id(self, session_id: int, display_name: Optional[str] = None):
        """Select a session as the assistant's transcript scope and load its lines.

        Moves the scope combo to Specific Session for this session (selecting
        a session always scopes to it) via `_switch_scope_to_specific`.
        """
        self._switch_scope_to_specific(session_id, display_name=display_name)
        logger.info(f"Selected session for assistant: {session_id}")
