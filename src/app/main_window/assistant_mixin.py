"""MainWindow assistant chat methods, moved verbatim from src/app/window.py (BU273)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget, QListWidgetItem, QScrollArea, QFrame, QSplitter,
)
from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from typing import Optional
from datetime import datetime
from .. import theme
from ..pixel_widgets import (
    PixelScopePrompt, aligned_bubble, aligned_bubble_with_time, bubble_of_row, PixelConversationDelegate,
)
from ...assistant.answer_modes import stored_evidence_presentation
from ...assistant.screenshot_contract import parse_screenshot_refs
from ...assistant.document_contract import parse_document_refs
from ...assistant.scope_offer import format_scope_offer_prompt, decline_scope_offer as apply_scope_offer_decline
from ..main_window.threads import RagBackfillThread
from ..window import _CANDIDATE_BTN_DEFAULT, _CANDIDATE_BTN_HANDOFF, _CANDIDATE_TITLE_DEFAULT, _CANDIDATE_TITLE_HANDOFF, logger

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QMenu = WindowName("QMenu")
QDialog = WindowName("QDialog")
AssistantQueryThread = WindowName("AssistantQueryThread")


class AssistantMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _load_past_conversations(self):
        """Load and display past conversations from the database."""
        try:
            conversations = self.session_manager.db.list_conversations()
            
            selected = getattr(self, '_selected_session_id', None)
            conversations.sort(key=lambda c: (selected is not None and c.get('session_id') == selected), reverse=True)
            self.conversations_list.clear()
            
            for conv in conversations:
                conv_id = conv['id']
                session_id = conv.get('session_id')
                title = conv.get('title')
                created_at = conv.get('created_at', 0)
                updated_at = conv.get('updated_at', 0)
                
                # Pixel sidebar card: a two-line title over a small date, both
                # laid out by PixelConversationDelegate (which also elides).
                date_str = datetime.fromtimestamp(updated_at).strftime("%d %b %Y · %H:%M")
                title_text = " ".join((title or f"Conversation #{conv_id}").split())

                item = QListWidgetItem(title_text)
                item.setData(PixelConversationDelegate.DATE_ROLE, date_str)
                item.setData(Qt.UserRole, conv_id)
                scope_hint = "Session-specific" if session_id else "Any session"
                item.setToolTip(f"{title_text}\n{scope_hint}")
                self.conversations_list.addItem(item)
            
            # Force UI update
            self.conversations_list.repaint()
            logger.info(f"Loaded {len(conversations)} conversations")
            
        except Exception as e:
            logger.warning(f"Failed to load past conversations: {str(e)}")

    def _on_conversation_selected(self, item):
        """Handle the selection of a conversation from the list."""
        conv_id = item.data(Qt.UserRole)
        if conv_id is None:
            return
        self._load_conversation(conv_id)

    def _load_conversation(self, conv_id):
        """Load a past conversation into the assistant panel by its id."""
        # Load this conversation in the assistant panel
        # First, get the conversation messages
        try:
            self._remember_chat_view()
            conversation = self.session_manager.db.get_conversation(conv_id)
            self._restore_chat_scope(conversation)
            messages = self.session_manager.db.get_messages(conv_id)
            
            # Clear the current answer display
            self._answer_container = QWidget()
            self._answer_layout = QVBoxLayout(self._answer_container)
            self._answer_layout.setSpacing(16)
            self._answer_layout.setContentsMargins(theme.px('xl', 42), theme.px('md', 18), theme.px('xl', 42), theme.px('md', 18))
            self._answer_layout.addStretch()
            # A reloaded conversation never re-creates the transient scope prompt (BU093)
            self._pending_scope_prompt = None
            # Only the first answer that pointed at a screenshot keeps its
            # pointer line; the chat then offers no more "View" buttons.
            self._screenshot_refs_shown = False

            # Display messages in the conversation view using the same method as new messages
            for msg in messages:
                role = msg.get('role', 'unknown')
                content = msg.get('content', '')
                document_names = []
                if role == 'assistant':
                    # BU150: the stored "Documents used:" line is the last one.
                    content, document_ids = parse_document_refs(content, None)
                    if document_ids:
                        document_names = self._stored_document_names(conv_id, document_ids)
                    stripped, _ = parse_screenshot_refs(content, ())
                    if stripped != content:
                        if self._screenshot_refs_shown:
                            content = stripped
                        self._screenshot_refs_shown = True

                # Use the same method as new messages to ensure proper formatting
                display = {}
                if role == 'user':
                    display['sent_at'] = msg.get('timestamp')
                presentation = stored_evidence_presentation(msg)
                if presentation:
                    display['presentation'] = presentation
                self._add_message_to_conversation(role, content, **display)
                self._add_document_badge_to_conversation(document_names)
            
            # Update the scroll area
            self._answer_scroll_area.setWidget(self._answer_container)
            if getattr(self, '_empty_chat_heading', None) is not None:
                # BU157: watch the new container for the empty-chat state.
                self._answer_container.installEventFilter(self)
                self._sync_empty_chat_state()
            
            # Store conversation ID for follow-up questions
            self._current_conversation_id = conv_id
            if hasattr(self, 'chat_name_label'):
                self.chat_name_label.setText(conversation.get('title') or f"Conversation #{conv_id}")
            self._restore_chat_view(conv_id)
            self._show_workspace("chat")
            
            self._on_status_update(f"Loaded conversation #{conv_id}")
            
        except Exception as e:
            logger.error(f"Failed to load conversation: {str(e)}")
            self._on_status_update(f"Error loading conversation: {str(e)}", is_error=True)

    def _show_conversation_context_menu(self, position):
        """Show a right-click menu for a past-conversation sidebar item."""
        item = self.conversations_list.itemAt(position)
        if item is None:
            return

        menu = QMenu(self.conversations_list)
        menu.setStyleSheet(self._ALL_SESSIONS_MENU_QSS)
        delete_action = menu.addAction("Delete")

        chosen_action = menu.exec(self.conversations_list.mapToGlobal(position))
        if chosen_action == delete_action:
            self._delete_conversation(item)

    def _delete_conversation(self, item):
        """Permanently delete a past conversation and every trace of it."""
        conv_id = item.data(Qt.UserRole)
        if conv_id is None:
            return

        prompt = QMessageBox(
            QMessageBox.Question,
            "Delete conversation",
            "Delete this conversation and all its messages? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.Cancel,
            self,
        )
        delete_button = prompt.button(QMessageBox.Yes)
        delete_button.setText("Delete conversation")
        delete_button.setProperty("destructive", True)
        prompt.setDefaultButton(QMessageBox.Cancel)
        if prompt.exec() != QMessageBox.Yes:
            return

        try:
            self.session_manager.db.delete_conversation(conv_id)

            # Drop any in-memory references the answer service holds.
            service = getattr(self, 'assistant_service', None)
            if service is not None and hasattr(service, 'forget_conversation'):
                try:
                    service.forget_conversation(conv_id)
                except Exception:
                    logger.warning(
                        f"forget_conversation({conv_id}) failed", exc_info=True
                    )

            # If the deleted conversation is the one on screen, reset the panel.
            if self._current_conversation_id == conv_id:
                self._on_new_chat_clicked()

            self._load_past_conversations()
            logger.info(f"Deleted conversation {conv_id}")
            self._on_status_update("Conversation deleted.")

        except Exception as e:
            logger.error(f"Failed to delete conversation {conv_id}: {str(e)}")
            QMessageBox.warning(
                self, 'Delete Failed',
                f"Could not delete the conversation: {str(e)}"
            )

    def _add_inserted_paragraph_to_view(self, text: str):
        """One plain cream bubble per paragraph: no prefix, no time, no
        grouping (BU138)."""
        row = aligned_bubble_with_time(
            text, variant='cream', align='left', max_width=250, time_text='')
        self._prepare_reading_row(row, 'assistant', transcript=True)
        row.setProperty('source', 'inserted')
        row.setProperty('find_text', text)
        self._transcription_layout.insertWidget(self._transcription_layout.count() - 1, row)

        return row

    def _add_message_to_conversation(self, role: str, text: str, *, sent_at='now', presentation=None):
        """Add a chat message, retaining saved sent times when loading history."""
        if not hasattr(self, '_answer_layout') or not self._answer_layout:
            return None

        if text == "Thinking..." and self._thinking_message_widget:
            self._thinking_message_widget.deleteLater()
            self._thinking_message_widget = None

        align = "right" if role == 'user' else "left"
        if role != 'assistant':
            presentation = None
        variant = "cream" if role == 'user' else self._answer_variant()
        row = aligned_bubble(text, variant=variant, align=align,
                             max_width=self._chat_bubble_width(role),
                             chat=True, presentation=presentation)
        row.setProperty('role', role)
        row.setProperty('message_text', text)
        row.setProperty('chat_presentation', presentation)
        if role == 'user':
            try:
                sent = datetime.now() if sent_at == 'now' else datetime.fromtimestamp(float(sent_at))
                tooltip = sent.strftime('Sent %b %d, %Y at %H:%M:%S')
            except (TypeError, ValueError, OverflowError, OSError):
                tooltip = 'Sent time unavailable'
            bubble = bubble_of_row(row)
            if bubble is not None:
                bubble.setToolTip(tooltip)
                bubble.label.setToolTip(tooltip)

        if text == "Thinking...":
            self._thinking_message_widget = row

        self._answer_layout.insertWidget(
            self._answer_layout.count() - 1,
            row
        )

        self._prepare_reading_row(row, role)
        self._scroll_answer_to_bottom()

        if hasattr(self, '_detached_answer_layout') and self._detached_answer_layout:
            self._add_message_to_detached_conversation(role, text, presentation=presentation)

        return row

    @staticmethod
    def _answer_variant() -> str:
        """Answers are plain text on the canvas in Boring Corporate (BU157)."""
        return "blue" if theme.is_pixel() else "plain"

    def _scroll_answer_to_bottom(self):
        """Jump the chat to its last message and keep following it.

        Sending or receiving a message always brings the chat down, even if
        the user had scrolled up. The jump itself happens in
        _on_answer_range_changed, once the new bubble has been laid out.
        """
        self._answer_autoscroll = True
        scroll_bar = self._answer_scroll_area.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.maximum())

    def _on_answer_scroll_changed(self, value: int):
        """Track whether the chat is scrolled to the bottom."""
        scroll_bar = self._answer_scroll_area.verticalScrollBar()
        self._answer_autoscroll = (scroll_bar.maximum() - value) <= 40

    def _on_answer_range_changed(self, minimum: int, maximum: int):
        """Keep the chat pinned to the bottom while auto-follow is on."""
        if getattr(self, '_answer_autoscroll', True):
            self._answer_scroll_area.verticalScrollBar().setValue(maximum)

    def _clear_conversation_view(self):
        """Clear all messages from the conversation view."""
        if hasattr(self, '_answer_layout') and self._answer_layout:
            # Remove all widgets except the stretch (last item)
            while self._answer_layout.count() > 1:
                item = self._answer_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        # Reset thinking message tracker
        self._thinking_message_widget = None
        # A rebuilt view holds no live scope prompt (BU093)
        self._pending_scope_prompt = None

    def _replace_thinking_message(self, new_text: str, *, presentation=None):
        """Replace the pixel 'Thinking...' bubble with the assistant response."""
        if not hasattr(self, '_answer_layout') or not self._answer_layout:
            return

        if self._thinking_message_widget:
            index = self._answer_layout.indexOf(self._thinking_message_widget)
            if index >= 0:
                self._answer_layout.takeAt(index)
                self._thinking_message_widget.deleteLater()

        self._thinking_message_widget = None
        self._add_message_to_conversation('assistant', new_text, presentation=presentation)

    def _on_scope_changed(self, index: int):
        """Handle scope selection change to load session transcripts.
        
        Args:
            index: The index of the selected scope option
        """
        scope_value = self.scope_combo.currentData()
        logger.info(f"Scope changed to: {scope_value}, selected_session_id: {self._selected_session_id}")

        # Keep the detached scope combo in sync (guarded against signal recursion)
        if not getattr(self, '_scope_sync_guard', False):
            if hasattr(self, '_detached_scope_combo') and self._detached_scope_combo:
                self._scope_sync_guard = True
                try:
                    self._detached_scope_combo.setCurrentIndex(index)
                finally:
                    self._scope_sync_guard = False

        if scope_value in ('current', 'any'):
            self._folder_scope_previous = scope_value
            self._folder_scope_ids = ()
            if self.scope_combo.findData('folders') >= 0:
                self._refresh_folder_scope_items()

        # Skip transcript reload when triggered from _clear_scope (it handles that itself)
        if getattr(self, '_clearing_scope', False):
            self._update_scope_label()
            return

        # Clear current transcriptions when scope changes
        self._clear_transcription_view()

        if scope_value == 'current':
            # Load transcripts from the current/active session
            # Allow live transcriptions to be shown (use allow_live=True)
            self._load_session_transcripts_for_current_session(allow_live=True)
        elif scope_value in ('any', 'folders'):
            # Any Session scope doesn't pin a session name in the search bar
            if getattr(self, '_search_input_shows_session', False):
                self._search_input_shows_session = False
                self.session_search_input.clear()
            # When scope is "Any Session", check if a specific session is selected
            if self._selected_session_id is not None:
                self._load_transcripts_for_session(self._selected_session_id)
            # Otherwise, keep it empty (waiting for session selection)
        
        # Update the scope label
        self._update_scope_label()

    def _register_answer_modes(self):
        """Answer with the modes from Settings > AI > Answer modes: the answer
        box sends a mode id as its agent id."""
        service = getattr(self, 'assistant_service', None)
        if service is None or not hasattr(service, 'set_answer_modes'):
            return
        from ...assistant.answer_modes import agent_registry
        service.set_answer_modes(agent_registry(self._read_preferences()))

    def _fill_answer_mode_combo(self, combo):
        """Fill an answer box's dropdown with the answer modes, the chosen one selected."""
        from ...assistant.answer_modes import default_mode_id, load_modes
        prefs = self._read_preferences()
        with QSignalBlocker(combo):
            combo.clear()
            for mode in load_modes(prefs):
                combo.addItem(mode.name, mode.id)
                combo.setItemData(combo.count() - 1, mode.tooltip, Qt.ToolTipRole)
            combo.setCurrentIndex(max(0, combo.findData(default_mode_id(prefs))))

    def _on_agent_combo_changed(self, _index=None):
        mode_id = self.agent_combo.currentData()
        if mode_id:
            from ...assistant.answer_modes import DEFAULT_PREF
            self._update_preferences({DEFAULT_PREF: mode_id})

    def _on_new_chat_clicked(self):
        """Handle the New Chat button click - resets conversation context."""
        self._remember_chat_view()
        self._show_workspace("chat")
        if hasattr(self, 'chat_name_label'):
            self.chat_name_label.setText("New conversation")
        self._current_conversation_id = None
        self._screenshot_refs_shown = False
        self.question_input.clear()
        self._clear_conversation_view()
        self._clear_candidates()
        
        # Also clear the detached window conversation if it exists
        if hasattr(self, '_detached_question_input') and self._detached_question_input:
            self._detached_question_input.clear()
        
        if hasattr(self, '_detached_answer_layout') and self._detached_answer_layout:
            # Remove all widgets except the stretch (last item)
            while self._detached_answer_layout.count() > 1:
                item = self._detached_answer_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

        self._pending_detached_scope_prompt = None

        # Refresh the conversations list
        self._load_past_conversations()
        
        self._on_status_update("New conversation started")

    def _on_ask_clicked(self):
        """Handle the Ask button click - wires to AssistantAnswerService."""
        if not self.ask_button.isEnabled():
            return
        # Get the question from the input
        question = self.question_input.toPlainText().strip()
        
        if not question:
            self._add_message_to_conversation('assistant', "Please enter a question.")
            return
        
        # Clear the search bar after getting the question
        self.question_input.clear()
        
        # Add user's question to conversation view
        self._add_message_to_conversation('user', question)

        # Clear previous candidates when asking a new question
        self._clear_candidates()
        # Retire any live BU093 scope offer - at most one may be open (BU093)
        self._retire_pending_scope_prompt()

        # Store the original question for potential retry
        self._current_question = question
        
        # Get selected agent
        agent_id = self.agent_combo.currentData()
        
        # Get scope from combo
        scope_value = self.scope_combo.currentData()  # "current" or "any"
        
        # Get active session ID if there's an active session
        active_session = self.session_manager.get_active_session()
        active_session_id = active_session.id if active_session else None
        
        # Get selected session ID from the sessions table (if any session is selected)
        # Falls back to getting session from conversation if conversation is selected
        selected_session_id = self._get_selected_session_id()

        # A chat created from a session keeps that session's focus, even after
        # another session is started or selected.
        if self._current_conversation_id is not None:
            conv = self.session_manager.db.get_conversation(self._current_conversation_id)
            if conv and conv.get('session_id') is not None:
                selected_session_id = conv.get('session_id')
        
        # Determine explicit_scope based on scope combo
        # When "current", use selected session if available, otherwise active session
        # When "any", use any_session to search all sessions
        if scope_value == "current":
            # Use selected session (from UI) if available, otherwise active session
            if selected_session_id is not None:
                explicit_scope = "current_session"
                active_session_id = selected_session_id  # Override: use selected session
            elif active_session_id is not None:
                explicit_scope = "current_session"
                # active_session_id already has the active session
            else:
                explicit_scope = "current_session"  # Will cause clarification
        else:
            explicit_scope = "any_session"
        
        # Record which scope produced the upcoming answer (for the bubble marker)
        self._last_scope_marker = self._scope_marker_text(
            explicit_scope, selected_session_id or active_session_id
        )
        folder_id = self._active_folder_scope()
        if folder_id is not None:
            self._last_scope_marker = self._folder_filter_text(folder_id)

        # Disable the Ask button while processing
        self.ask_button.setEnabled(False)
        self._add_message_to_conversation('assistant', "Thinking...")
        
        # Run the assistant service call in the background using QTimer to keep UI responsive
        QTimer.singleShot(50, lambda: self._run_assistant_query(
            question=question,
            agent_id=agent_id,
            explicit_scope=explicit_scope,
            active_session_id=active_session_id,
            selected_session_id=selected_session_id,
            folder_id=folder_id,
        ))

    def _run_assistant_query(
        self,
        question: str,
        agent_id: str,
        explicit_scope: str,
        active_session_id: Optional[int],
        selected_session_id: Optional[int],
        folder_id: Optional[tuple[Optional[int], ...]] = None,
    ):
        """Execute the assistant query in a background thread."""
        # Wait for any previous thread to finish before starting a new one
        if self._assistant_thread is not None and self._assistant_thread.isRunning():
            self._assistant_thread.wait()
        
        # Create and configure the thread
        self._assistant_thread = AssistantQueryThread(
            assistant_service=self.assistant_service,
            question=question,
            agent_id=agent_id,
            explicit_scope=explicit_scope,
            active_session_id=active_session_id,
            selected_session_id=selected_session_id,
            conversation_id=self._current_conversation_id,
            folder_id=folder_id,
        )
        
        # Connect signals to handlers
        self._assistant_thread.finished_signal.connect(self._on_assistant_query_finished)
        self._assistant_thread.error_signal.connect(self._on_assistant_query_error)
        # Drop the reference only once run() has fully returned: finished_signal
        # fires before run()'s finally block, and a QThread garbage-collected
        # while still running aborts the process.
        thread = self._assistant_thread
        thread.finished.connect(lambda t=thread: self._on_assistant_thread_done(t))

        # Start the thread
        self._assistant_thread.start()

    def _on_assistant_thread_done(self, thread):
        if self._assistant_thread is thread:
            self._assistant_thread = None

    def _on_assistant_query_finished(self, response):
        """Handle the assistant query response."""
        # Re-enable the Ask button
        self.ask_button.setEnabled(True)
        
        # Handle the response
        if response.success:
            # Clear candidates on successful answer (preserve the question so a
            # BU090 handoff pick can re-ask it).
            pending_question = self._current_question
            self._clear_candidates()
            self._current_question = pending_question
            answer_text = self._drop_repeat_screenshot_pointer(
                response.answer or "", response.screenshot_refs
            )
            # Replace "Thinking..." with the actual response
            presentation = getattr(getattr(self, '_assistant_thread', None), 'presentation', None)
            self._replace_thinking_message(answer_text + self._scope_suffix(), presentation=presentation)
            # BU150: documents the answer used -> badge under the bubble.
            self._add_document_badge_to_conversation(
                [ref['name'] for ref in response.document_refs])
            # BU108/BU109: the answer points at screenshots -> "View" buttons.
            if response.screenshot_refs:
                self._add_screenshot_refs_to_conversation(response.screenshot_refs)
            # BU092/BU093: the answer points at a concrete meeting -> in-chat
            # prompt offering a scope switch (with a "choose another" path to
            # the full candidate list). No standalone auto-picker any more.
            if response.scope_offer is not None:
                self._add_scope_offer_to_conversation(
                    response.scope_offer, response.candidate_sessions
                )
            # Save conversation_id for follow-up questions
            if response.conversation_id:
                self._current_conversation_id = response.conversation_id
                logger.info(f"New conversation created with ID: {response.conversation_id}")
                # Refresh the conversations list to show the new conversation (use QTimer to ensure it runs in main thread)
                QTimer.singleShot(0, self._load_past_conversations)
            self._on_status_update("Answer received")
        elif response.needs_clarification:
            # Show clarification question and candidates
            clarification_text = response.clarification_question or ""
            # Replace "Thinking..." with clarification
            self._replace_thinking_message(clarification_text)
            
            # Display candidates if available
            if response.candidates:
                self._display_candidates(response.candidates)
            else:
                # Hide candidate UI if no candidates
                self._clear_candidates()
                
            self._on_status_update("Clarification needed")
        else:
            # Show error
            error_text = response.error or "Unknown error occurred"
            self._add_message_to_conversation('assistant', f"Error: {error_text}")
            self._on_status_update(f"Assistant error: {error_text}", is_error=True)
            # Clear candidates on error
            self._clear_candidates()

    def _on_assistant_query_error(self, error_message: str):
        """Handle assistant query errors."""
        # Re-enable the Ask button
        self.ask_button.setEnabled(True)
        
        logger.error(f"Assistant query failed: {error_message}")
        import traceback
        logger.error(traceback.format_exc())
        self._add_message_to_conversation('assistant', f"Error: {error_message}")
        self._on_status_update(f"Assistant error: {error_message}", is_error=True)
        # Clear candidates on exception
        self._clear_candidates()

    def _add_scope_offer_to_conversation(self, offer, candidates=None):
        """Insert the pixel-themed scope switch prompt right after the answer
        bubble, then mirror it into the detached window. Transient UI only -
        never persisted, never rebuilt on conversation reload.

        `candidates` are the routed sessions; the prompt's "Choose another
        session" link opens the picker seeded with them.
        """
        self._retire_pending_scope_prompt()
        candidates = list(candidates or [])

        if hasattr(self, '_answer_layout') and self._answer_layout:
            prompt = PixelScopePrompt(
                format_scope_offer_prompt(offer.session_name, offer.start_time),
                max_width=400,
                allow_choose_another=bool(candidates),
            )
            prompt.accepted.connect(lambda o=offer: self._on_scope_offer_accepted(o))
            prompt.declined.connect(lambda o=offer: self._on_scope_offer_declined(o))
            prompt.choose_another.connect(
                lambda c=candidates: self._display_candidates(c, handoff=True)
                if c else None
            )

            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(0)
            row_layout.addWidget(prompt, 0, Qt.AlignLeft)
            row_layout.addStretch(1)

            self._answer_layout.insertWidget(self._answer_layout.count() - 1, row)
            self._pending_scope_prompt = prompt
            self._scroll_answer_to_bottom()

        if hasattr(self, '_detached_answer_layout') and self._detached_answer_layout:
            self._add_scope_offer_to_detached_conversation(offer, candidates)

    def _retire_pending_scope_prompt(self, record: str = "> No longer offered."):
        """Collapse any live, unanswered scope prompt (both views) so at most
        one offer is ever live. `record` is the static line it collapses to.
        """
        prompt = self._pending_scope_prompt
        if prompt is not None:
            try:
                prompt.retire(record)
            except RuntimeError:
                pass  # widget already deleted with the conversation view
            self._pending_scope_prompt = None

        detached = self._pending_detached_scope_prompt
        if detached is not None:
            _frame, yes_btn, _no_btn, settle = detached
            try:
                if yes_btn.isEnabled():
                    settle(record)
            except RuntimeError:
                pass
            self._pending_detached_scope_prompt = None

    def _switch_scope_to_specific(self, session_id: int, display_name: Optional[str] = None):
        """Select `session_id` and move the scope combo to Specific Session
        through the normal signal path, so the detached combo, the transcript
        panel and the scope label all follow (`_on_scope_changed` guards the
        recursion via `_scope_sync_guard`). Also pins the session's name in
        the search bar for as long as it stays selected.

        Args:
            display_name: Text to show in the search bar. Defaults to the
                bare session name; pass the caller's own (e.g. completer)
                display text to preserve richer formatting.
        """
        self._selected_session_id = session_id
        name = display_name or self._session_name_for_id(session_id)
        if name and hasattr(self, 'session_search_input'):
            self.session_search_input.setText(name)
            self._search_input_shows_session = True
        index = self.scope_combo.findData("current")
        if index < 0:
            self._update_scope_label()
            return
        if self.scope_combo.currentIndex() == index:
            self._on_scope_changed(index)
        else:
            self.scope_combo.setCurrentIndex(index)

    def _on_scope_offer_accepted(self, offer):
        """YES: open a blank new chat scoped to the offered session.

        Nothing is re-asked - the Any Session question stays in its own
        conversation. The new chat starts empty, with the scope combo moved
        to Specific Session for `offer.session_id` (transcript panel and scope
        label follow), so the user types their next question there already
        scoped to that meeting.
        """
        self._retire_pending_scope_prompt("> Switched to that session.")
        self._on_new_chat_clicked()
        self._switch_scope_to_specific(offer.session_id)

    def _on_scope_offer_declined(self, offer):
        """NO: record the decline so this session is not offered again in the
        conversation.
        """
        self._retire_pending_scope_prompt("> Kept Any Session.")
        apply_scope_offer_decline(
            offer, self._current_conversation_id, self.assistant_service.decline_scope_offer
        )
        self._on_status_update("Kept Any Session scope")

    def _on_reindex_all_clicked(self):
        """Run the BU091 corpus backfill on a background thread (force rebuild)."""
        if getattr(self, "_rag_backfill_thread", None) is not None and self._rag_backfill_thread.isRunning():
            self._on_status_update("Reindex already running", is_error=True)
            return

        reply = QMessageBox.question(
            self,
            "Reindex All",
            "Rebuild the RAG index (chunks, embeddings and session profiles) "
            "for every session?\n\nThis runs in the background and may take a "
            "while on a large history.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        self._reindex_action.setEnabled(False)
        self._on_status_update("Reindex started...")

        self._rag_backfill_thread = RagBackfillThread(self.session_manager.db, force=True)
        self._rag_backfill_thread.progress_signal.connect(
            lambda done, total: self._on_status_update(f"Reindexing sessions {done}/{total}")
        )
        self._rag_backfill_thread.finished_signal.connect(self._on_reindex_finished)
        self._rag_backfill_thread.error_signal.connect(self._on_reindex_error)
        # Same as the assistant thread: release it only after run() returns.
        self._rag_backfill_thread.finished.connect(self._on_reindex_thread_done)
        self._rag_backfill_thread.start()

    def _on_reindex_thread_done(self):
        self._rag_backfill_thread = None

    def _on_reindex_finished(self, summary: dict):
        self._reindex_action.setEnabled(True)
        note = "" if summary.get("embeddings") else " (lexical only - embedding model unavailable)"
        self._on_status_update(
            f"Reindex complete: {summary.get('processed', 0)}/{summary.get('sessions', 0)} "
            f"sessions, {summary.get('failed', 0)} failed{note}"
        )
        try:
            from ...rag.router import invalidate_profile_cache
            invalidate_profile_cache()
        except Exception:
            logger.debug("Could not invalidate RAG profile cache", exc_info=True)

    def _on_reindex_error(self, message: str):
        self._reindex_action.setEnabled(True)
        self._on_status_update(f"Reindex failed: {message}", is_error=True)

    def _display_candidates(self, candidates: list, handoff: bool = False):
        """Display candidate sessions for user selection.

        Args:
            candidates: List of candidate session dictionaries with session_id,
                       session_name, and start_time keys.
            handoff: When True, relabel the picker toward asking in Specific
                     Session (BU090 Any Session -> detail handoff).
        """
        from datetime import datetime

        self._candidate_title.setText(
            _CANDIDATE_TITLE_HANDOFF if handoff else _CANDIDATE_TITLE_DEFAULT
        )
        self.use_candidate_button.setText(
            _CANDIDATE_BTN_HANDOFF if handoff else _CANDIDATE_BTN_DEFAULT
        )

        self._current_candidates = candidates
        self._candidate_list_widget.clear()
        
        for candidate in candidates:
            session_name = candidate.get('session_name', 'Unknown')
            session_id = candidate.get('session_id', 0)
            start_time = candidate.get('start_time', 0)
            
            # Format display text
            if start_time:
                try:
                    dt = datetime.fromtimestamp(start_time)
                    display_text = f"{session_name} - {dt.strftime('%Y-%m-%d %H:%M')}"
                except Exception:
                    display_text = f"{session_name} (ID: {session_id})"
            else:
                display_text = f"{session_name} (ID: {session_id})"
            
            item = QListWidgetItem(display_text)
            item.setData(Qt.UserRole, session_id)
            self._candidate_list_widget.addItem(item)
        
        self.candidate_group.setVisible(True)
        self.use_candidate_button.setEnabled(False)

    def _clear_candidates(self):
        """Clear candidate selection UI."""
        self._current_candidates = []
        self._current_question = None
        self._candidate_list_widget.clear()
        self.candidate_group.setVisible(False)
        self.use_candidate_button.setEnabled(False)
        self._candidate_title.setText(_CANDIDATE_TITLE_DEFAULT)
        self.use_candidate_button.setText(_CANDIDATE_BTN_DEFAULT)

    def _on_candidate_selected(self, item: QListWidgetItem):
        """Handle candidate selection - enable the use button.
        
        Args:
            item: The selected list widget item
        """
        self.use_candidate_button.setEnabled(item is not None)

    def _on_use_candidate_clicked(self):
        """Handle the Use Selected Session button click - retry with selected session."""
        selected_items = self._candidate_list_widget.selectedItems()
        if not selected_items:
            return
        
        item = selected_items[0]
        selected_session_id = item.data(Qt.UserRole)
        
        if selected_session_id and self._current_question:
            # Disable button during processing
            self.use_candidate_button.setEnabled(False)
            
            # Get current settings
            agent_id = self.agent_combo.currentData()
            
            # Run query with selected session (force current_session scope)
            QTimer.singleShot(50, lambda: self._run_assistant_query(
                question=self._current_question,
                agent_id=agent_id,
                explicit_scope="current_session",
                active_session_id=None,
                selected_session_id=selected_session_id
            ))

    def _on_past_conversations_clicked(self):
        """Show a dialog with past assistant conversations."""
        # Get database instance
        db = self.session_manager.db
        
        # Get all conversations
        try:
            conversations = db.list_conversations()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to load conversations: {str(e)}")
            return
        
        # Create dialog
        dialog = QDialog(self)
        dialog.setWindowTitle("Past Conversations")
        dialog.resize(600, 500)
        
        main_layout = QVBoxLayout(dialog)
        
        if not conversations:
            # No conversations yet
            no_conv_label = QLabel("No past conversations yet.\nStart a new conversation with the Assistant!")
            no_conv_label.setAlignment(Qt.AlignCenter)
            main_layout.addWidget(no_conv_label)
            
            close_button = QPushButton("Close")
            close_button.clicked.connect(dialog.close)
            main_layout.addWidget(close_button)
            
            dialog.exec_()
            return
        
        # Create split layout: list on left, messages on right
        split_layout = QSplitter(Qt.Horizontal)
        
        # Left side: conversation list
        list_widget = QListWidget()
        list_widget.setMaximumWidth(200)
        
        # Right side: messages display
        messages_scroll = QScrollArea()
        messages_widget = QWidget()
        messages_layout = QVBoxLayout(messages_widget)
        messages_scroll.setWidget(messages_widget)
        messages_scroll.setWidgetResizable(True)
        
        # Store conversation data
        conversation_data = {}
        
        for conv in conversations:
            conv_id = conv['id']
            session_id = conv.get('session_id')
            title = conv.get('title')
            created_at = conv.get('created_at', 0)
            updated_at = conv.get('updated_at', 0)
            
            # Format display text
            from datetime import datetime
            date_str = datetime.fromtimestamp(updated_at).strftime("%Y-%m-%d %H:%M")
            
            if title:
                display_text = f"{title}\n{date_str}"
            else:
                display_text = f"Conversation #{conv_id}\n{date_str}"
            
            # Add scope indicator
            if session_id:
                display_text += "\n(Session-specific)"
            else:
                display_text += "\n(All sessions)"
            
            item = QListWidgetItem(display_text)
            item.setData(Qt.UserRole, conv_id)
            list_widget.addItem(item)
            
            conversation_data[conv_id] = conv
        
        split_layout.addWidget(list_widget)
        split_layout.addWidget(messages_scroll)
        split_layout.setStretchFactor(0, 1)
        split_layout.setStretchFactor(1, 2)
        
        main_layout.addWidget(split_layout)
        
        # Close button
        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.close)
        main_layout.addWidget(close_button)
        
        # Handle selection
        def on_selection_changed():
            selected_items = list_widget.selectedItems()
            if not selected_items:
                return
            
            conv_id = selected_items[0].data(Qt.UserRole)
            
            # Clear previous messages
            while messages_layout.count():
                item = messages_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            
            # Get messages for this conversation
            try:
                messages = db.get_messages(conv_id)
            except Exception as e:
                messages_label = QLabel(f"Error loading messages: {str(e)}")
                messages_layout.addWidget(messages_label)
                return
            
            if not messages:
                no_msg_label = QLabel("No messages in this conversation.")
                messages_layout.addWidget(no_msg_label)
                return
            
            # Display messages
            for msg in messages:
                role = msg.get('role', 'unknown')
                content = msg.get('content', '')
                timestamp = msg.get('timestamp', 0)
                time_str = datetime.fromtimestamp(timestamp).strftime("%H:%M")
                
                # Create message bubble
                msg_frame = QFrame()
                msg_frame.setFrameShape(QFrame.StyledPanel)
                msg_layout = QVBoxLayout(msg_frame)
                
                # Role label
                role_label = QLabel(f"{role.capitalize()} - {time_str}")
                role_font = role_label.font()
                role_font.setBold(True)
                role_label.setFont(role_font)
                
                if role == 'user':
                    role_label.setStyleSheet(f"color: {_C.SKY_600};")
                elif role == 'assistant':
                    role_label.setStyleSheet(f"color: {_C.GREEN_750};")
                
                msg_layout.addWidget(role_label)
                
                # Content
                content_label = QLabel(content)
                content_label.setWordWrap(True)
                msg_layout.addWidget(content_label)
                
                messages_layout.addWidget(msg_frame)
            
            messages_layout.addStretch()
        
        list_widget.itemClicked.connect(on_selection_changed)

        dialog.exec_()
