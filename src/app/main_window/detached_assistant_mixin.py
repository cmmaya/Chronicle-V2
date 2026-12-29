"""MainWindow detached assistant window methods, moved verbatim from src/app/window.py (BU273)."""
from .. import theme
from ..theme import PALETTE as _C
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget, QGroupBox, QComboBox, QScrollArea, QTextEdit, QFrame, QAbstractItemView,
)
from PySide6.QtCore import Qt, QTimer
from typing import Optional
from ..pixel_widgets import chat_markdown_to_html
from ..chat_presentation import chat_font_css
from ...assistant.answer_modes import configured_evidence_presentation
from ...assistant.scope_offer import format_scope_offer_prompt
from ..window import _CANDIDATE_BTN_DEFAULT, _CANDIDATE_BTN_HANDOFF, _CANDIDATE_TITLE_HANDOFF, logger

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QDialog = WindowName("QDialog")


class DetachedAssistantMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _add_message_to_detached_conversation(self, role: str, text: str, *, presentation=None):
        """Add a message to the detached window's conversation view.
        
        Args:
            role: 'user' or 'assistant'
            text: The message text
        """
        if not hasattr(self, '_detached_answer_layout') or not self._detached_answer_layout:
            return
        
        # Create a bubble frame
        bubble_frame = QFrame()
        bubble_frame.setFrameShape(QFrame.StyledPanel)
        bubble_frame.setFrameShadow(QFrame.Raised)
        
        # Set layout for the bubble
        bubble_layout = QVBoxLayout(bubble_frame)
        bubble_layout.setContentsMargins(theme.px('sm', 10), 8, theme.px('sm', 10), 8)
        bubble_layout.setSpacing(4)
        
        # Header with role label
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        
        role_label = QLabel(f"{'You' if role == 'user' else 'Assistant'}")
        role_font = role_label.font()
        role_font.setPointSize(10)
        role_font.setBold(True)
        role_label.setFont(role_font)
        
        header_layout.addWidget(role_label)
        header_layout.addStretch()
        bubble_layout.addLayout(header_layout)
        
        # Message text
        text_label = QLabel()
        text_label.setTextFormat(Qt.RichText)
        text_label.setText(chat_markdown_to_html(text, presentation if role == 'assistant' else None))
        text_label.setStyleSheet(f"QLabel {{ {chat_font_css()} }}")
        text_label.setWordWrap(True)
        text_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bubble_layout.addWidget(text_label)
        
        # Style based on role
        if role == 'user':
            bubble_frame.setStyleSheet(f"""
                QFrame {{
                    background-color: {_C.SKY_050};
                    border-radius: 10px;
                    border: 1px solid {_C.SKY_250_A};
                }}
            """)
        else:
            bubble_frame.setStyleSheet(f"""
                QFrame {{
                    background-color: {_C.GREEN_050};
                    border-radius: 10px;
                    border: 1px solid {_C.GREEN_250_B};
                }}
            """)
        
        # Add to layout (before the stretch)
        self._detached_answer_layout.insertWidget(
            self._detached_answer_layout.count() - 1,
            bubble_frame
        )
        
        # Store role and text as properties for later retrieval
        bubble_frame.setProperty('role', role)
        bubble_frame.setProperty('message_text', text)
        
        # Auto-scroll to bottom
        self._detached_answer_scroll.verticalScrollBar().setValue(
            self._detached_answer_scroll.verticalScrollBar().maximum()
        )

    def _on_detached_scope_changed(self, index: int):
        """Propagate a detached-window scope change to the main combo."""
        if getattr(self, '_scope_sync_guard', False):
            return
        self._scope_sync_guard = True
        try:
            # Fires _on_scope_changed, which performs the transcript reload;
            # the guard only suppresses the echo back to the detached combo.
            self.scope_combo.setCurrentIndex(index)
        finally:
            self._scope_sync_guard = False

    def _add_scope_offer_to_detached_conversation(self, offer, candidates=None):
        """Mirror the scope switch prompt in the detached window using its own
        plainer QFrame bubble style and plain QPushButtons (BU093).
        """
        prompt_text = format_scope_offer_prompt(offer.session_name, offer.start_time)
        candidates = list(candidates or [])

        frame = QFrame()
        frame.setFrameShape(QFrame.StyledPanel)
        frame.setStyleSheet(
            f"QFrame {{ background-color: {_C.SKY_050}; border-radius: 10px; border: 1px solid {_C.SKY_250_A}; }}"
        )
        v = QVBoxLayout(frame)
        v.setContentsMargins(theme.px('sm', 10), 8, theme.px('sm', 10), 8)
        v.setSpacing(theme.px('sm', 6))

        label = QLabel(prompt_text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(label)

        yes_btn = QPushButton("YES")
        no_btn = QPushButton("NO")
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.addWidget(yes_btn)
        btn_row.addWidget(no_btn)
        btn_row.addStretch(1)
        v.addLayout(btn_row)

        other_btn = QPushButton("Choose another session")
        other_btn.setFlat(True)
        other_btn.setStyleSheet(
            f"QPushButton {{ color: {_C.SKY_600_B}; background: transparent; border: none;"
            " text-align: left; padding: 0; text-decoration: underline; }"
        )
        other_btn.setVisible(bool(candidates))
        v.addWidget(other_btn)

        def settle(record: str):
            for b in (yes_btn, no_btn, other_btn):
                b.setEnabled(False)
                b.hide()
            label.setText(f"{prompt_text}\n\n{record}")

        def on_yes(_=False):
            if not yes_btn.isEnabled():
                return
            settle("> Scope switched to Specific Session.")
            self._on_scope_offer_accepted(offer)

        def on_no(_=False):
            if not no_btn.isEnabled():
                return
            settle("> Kept Any Session.")
            self._on_scope_offer_declined(offer)

        def on_other(_=False):
            if other_btn.isEnabled() and candidates:
                self._display_detached_candidates(candidates, handoff=True)

        yes_btn.clicked.connect(on_yes)
        no_btn.clicked.connect(on_no)
        other_btn.clicked.connect(on_other)

        self._detached_answer_layout.insertWidget(
            self._detached_answer_layout.count() - 1, frame
        )
        self._pending_detached_scope_prompt = (frame, yes_btn, no_btn, settle)
        self._detached_answer_scroll.verticalScrollBar().setValue(
            self._detached_answer_scroll.verticalScrollBar().maximum()
        )

    def _on_detach_assistant(self):
        """Create a detached window for the assistant chat panel."""
        if self._detached_assistant_window:
            # Window already exists, just bring it to front
            self._detached_assistant_window.show()
            self._detached_assistant_window.activateWindow()
            self._detached_assistant_window.raise_()
            return
        
        # Create detached window with no parent (standalone window)
        # This ensures it doesn't minimize when main window minimizes
        self._detached_assistant_window = QDialog(None)  # No parent - standalone window
        self._detached_assistant_window.setWindowTitle('Assistant Chat')
        self._detached_assistant_window.resize(450, 600)
        
        # Set window flags: stay on top but not as modal
        self._detached_assistant_window.setWindowFlags(
            Qt.Window | 
            Qt.WindowStaysOnTopHint | 
            Qt.WindowCloseButtonHint | 
            Qt.WindowMinimizeButtonHint |
            Qt.FramelessWindowHint
        )
        
        # Prevent the detached window from activating the main window when minimized
        self._detached_assistant_window.setAttribute(Qt.WA_QuitOnClose, False)
        
        # Create main layout
        main_layout = QVBoxLayout(self._detached_assistant_window)
        
        # Title
        title_label = QLabel('Assistant Chat')
        title_font = title_label.font()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        main_layout.addWidget(title_label)
        
        # Agent selector
        agent_layout = QHBoxLayout()
        agent_label = QLabel("Agent:")
        agent_layout.addWidget(agent_label)
        
        # Create agent combo for detached window (copies main window's agents)
        self._detached_agent_combo = QComboBox()
        self._fill_answer_mode_combo(self._detached_agent_combo)
        self._detached_agent_combo.setMinimumHeight(50)
        self._detached_agent_combo.setMinimumWidth(200)
        self._detached_agent_combo.setMaximumWidth(220)
        agent_layout.addWidget(self._detached_agent_combo)
        
        # Scope selector
        scope_label = QLabel("Scope:")
        agent_layout.addWidget(scope_label)
        
        self._detached_scope_combo = QComboBox()
        for i in range(self.scope_combo.count()):
            self._detached_scope_combo.addItem(
                self.scope_combo.itemText(i),
                self.scope_combo.itemData(i)
            )
        # Preserve the current selection from main window
        self._detached_scope_combo.setCurrentIndex(self.scope_combo.currentIndex())
        self._refresh_folder_scope_items()
        self._detached_scope_combo.activated.connect(self._activate_folder_scope)
        # Sync scope changes back to main window (guarded against signal recursion)
        self._detached_scope_combo.currentIndexChanged.connect(
            self._on_detached_scope_changed
        )
        agent_layout.addWidget(self._detached_scope_combo)
        
        agent_layout.addStretch()
        main_layout.addLayout(agent_layout)
        
        # Answer display (scrollable conversation on top)
        answer_label = QLabel("Answer:")
        main_layout.addWidget(answer_label)
        
        # Create scrollable conversation view for detached window
        self._detached_answer_scroll = QScrollArea()
        self._detached_answer_scroll.setWidgetResizable(True)
        self._detached_answer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        
        # Container for conversation messages
        self._detached_answer_container = QWidget()
        self._detached_answer_layout = QVBoxLayout(self._detached_answer_container)
        self._detached_answer_layout.setSpacing(theme.px('sm', 10))
        self._detached_answer_layout.setContentsMargins(theme.px('xs', 5), theme.px('xs', 5), theme.px('xs', 5), theme.px('xs', 5))
        self._detached_answer_layout.addStretch()  # Push content to top
        
        self._detached_answer_scroll.setWidget(self._detached_answer_container)
        self._detached_answer_scroll.setMinimumHeight(300)
        self._detached_answer_scroll.setMaximumHeight(500)
        main_layout.addWidget(self._detached_answer_scroll)
        
        # Question input (on bottom)
        question_label = QLabel("Question:")
        main_layout.addWidget(question_label)
        
        self._detached_question_input = QTextEdit()
        self._detached_question_input.setPlaceholderText("Ask a question about your sessions...")
        self._detached_question_input.setMaximumHeight(80)
        main_layout.addWidget(self._detached_question_input)
        
        # Ask button
        button_layout = QHBoxLayout()
        
        self._detached_ask_button = QPushButton("Ask")
        self._detached_ask_button.clicked.connect(self._on_detached_ask_clicked)
        button_layout.addWidget(self._detached_ask_button)
        
        self._detached_new_chat_button = QPushButton("New Chat")
        self._detached_new_chat_button.clicked.connect(self._on_new_chat_clicked)
        button_layout.addWidget(self._detached_new_chat_button)
        
        button_layout.addStretch()
        main_layout.addLayout(button_layout)
        
        # Candidate session selection (initially hidden) - same as main window
        self._detached_candidate_group = QGroupBox("Select a Session:")
        candidate_layout = QVBoxLayout()
        
        self._detached_candidate_list = QListWidget()
        self._detached_candidate_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self._detached_candidate_list.setMaximumHeight(100)
        self._detached_candidate_list.itemClicked.connect(self._on_detached_candidate_selected)
        candidate_layout.addWidget(self._detached_candidate_list)
        
        self._detached_use_candidate_button = QPushButton("Use Selected Session")
        self._detached_use_candidate_button.clicked.connect(self._on_detached_use_candidate)
        self._detached_use_candidate_button.setEnabled(False)
        candidate_layout.addWidget(self._detached_use_candidate_button)
        
        self._detached_candidate_group.setLayout(candidate_layout)
        self._detached_candidate_group.setVisible(False)
        main_layout.addWidget(self._detached_candidate_group)
        
        # Copy existing conversation from main window to detached window
        self._copy_conversation_to_detached()
        
        # Connect main window's answer display to also update detached window
        # This keeps both windows in sync when main window gets an answer
        
        self._detached_assistant_window.show()

    def _copy_conversation_to_detached(self):
        """Copy all existing conversation messages from main window to detached window."""
        if not hasattr(self, '_answer_layout') or not self._answer_layout:
            return
        
        if not hasattr(self, '_detached_answer_layout') or not self._detached_answer_layout:
            return
        
        # Iterate through all message widgets in the main conversation (excluding stretch)
        for i in range(self._answer_layout.count() - 1):
            item = self._answer_layout.itemAt(i)
            if item and item.widget():
                original_frame = item.widget()
                
                # Get the role from the property we stored earlier
                role = original_frame.property('role')
                if not role:
                    continue
                
                # Get the text from the property we stored
                text = original_frame.property('message_text')
                if not text:
                    continue
                
                if text:
                    # Add to detached window
                    self._add_message_to_detached_conversation(
                        role, text, presentation=original_frame.property('chat_presentation'))

    def _on_detached_ask_clicked(self):
        """Handle the Ask button click in the detached assistant window."""
        if not self.ask_button.isEnabled() or not self._detached_ask_button.isEnabled():
            return
        # Get the question from the detached input
        question = self._detached_question_input.toPlainText().strip()
        
        if not question:
            self._add_message_to_conversation('assistant', "Please enter a question.")
            return
        
        # Clear the search bar after getting the question
        self._detached_question_input.clear()
        
        # Add user's question to conversation view
        self._add_message_to_conversation('user', question)

        # Clear previous candidates when asking a new question
        self._detached_candidate_group.setVisible(False)
        # Retire any live BU093 scope offer - at most one may be open (BU093)
        self._retire_pending_scope_prompt()

        # Store the original question for potential retry
        self._current_question = question
        
        # Get selected agent
        agent_id = self._detached_agent_combo.currentData()
        
        # Get scope from combo
        scope_value = self._detached_scope_combo.currentData()
        explicit_scope = "current_session" if scope_value == "current" else "any_session"
        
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
        self._detached_ask_button.setEnabled(False)
        self._add_message_to_conversation('assistant', "Thinking...")
        
        if folder_id is not None:
            self.ask_button.setEnabled(False)
            self._run_assistant_query(question, agent_id, explicit_scope,
                                      active_session_id, selected_session_id, folder_id)
            self._assistant_thread.finished.connect(self._enable_detached_ask)
            return

        # Run the assistant service call in the background
        QTimer.singleShot(50, lambda: self._run_detached_assistant_query(
            question=question,
            agent_id=agent_id,
            explicit_scope=explicit_scope,
            active_session_id=active_session_id,
            selected_session_id=selected_session_id,
            conversation_id=self._current_conversation_id,
        ))

    def _enable_detached_ask(self):
        self._detached_ask_button.setEnabled(True)

    def _run_detached_assistant_query(
        self,
        question: str,
        agent_id: str,
        explicit_scope: str,
        active_session_id: Optional[int],
        selected_session_id: Optional[int],
        conversation_id: Optional[int],
    ):
        """Execute the detached assistant's current/any session query."""
        try:
            # Call the assistant service
            presentation = configured_evidence_presentation(self.assistant_service, agent_id)
            response = self.assistant_service.ask(
                question=question,
                agent_id=agent_id,
                explicit_scope=explicit_scope,
                active_session_id=active_session_id,
                selected_session_id=selected_session_id,
                conversation_id=conversation_id
            )
            
            # Handle the response
            if response.success:
                # Clear candidates on successful answer
                self._detached_candidate_group.setVisible(False)
                answer_text = self._drop_repeat_screenshot_pointer(
                    response.answer or "", response.screenshot_refs
                )
                # Add assistant's response to conversation view
                self._add_message_to_conversation(
                    'assistant', answer_text + self._scope_suffix(), presentation=presentation)
                self._add_document_badge_to_conversation(
                    [ref['name'] for ref in response.document_refs])
                if response.screenshot_refs:
                    self._add_screenshot_refs_to_conversation(response.screenshot_refs)
                if response.scope_offer is not None:
                    self._add_scope_offer_to_conversation(
                        response.scope_offer, response.candidate_sessions
                    )
                # Save conversation_id for follow-up questions
                if response.conversation_id:
                    self._current_conversation_id = response.conversation_id
                    logger.info(f"New conversation created with ID (detached): {response.conversation_id}")
                    # Refresh the conversations list to show the new conversation (use QTimer to ensure it runs in main thread)
                    QTimer.singleShot(0, self._load_past_conversations)
                self._on_status_update("Answer received")
            elif response.needs_clarification:
                # Show clarification question and candidates
                clarification_text = response.clarification_question or ""
                self._add_message_to_conversation('assistant', clarification_text)
                
                # Display candidates in detached window
                if response.candidates:
                    self._display_detached_candidates(response.candidates)
                else:
                    self._detached_candidate_group.setVisible(False)
                    
                self._on_status_update("Clarification needed")
            else:
                # Show error
                error_text = response.error or "Unknown error occurred"
                self._add_message_to_conversation('assistant', f"Error: {error_text}")
                self._on_status_update(f"Assistant error: {error_text}", is_error=True)
                # Clear candidates on error
                self._detached_candidate_group.setVisible(False)
                
        except Exception as e:
            logger.error(f"Assistant query failed (detached): {str(e)}")
            import traceback
            logger.error(traceback.format_exc())
            self._add_message_to_conversation('assistant', f"Error: {str(e)}")
            self._on_status_update(f"Assistant error: {str(e)}", is_error=True)
            # Clear candidates on exception
            self._detached_candidate_group.setVisible(False)
        finally:
            # Re-enable the Ask button
            self._detached_ask_button.setEnabled(True)

    def _display_detached_candidates(self, candidates: list, handoff: bool = False):
        """Display candidate sessions in the detached window for selection."""
        self._detached_candidate_group.setTitle(
            _CANDIDATE_TITLE_HANDOFF.title() + ":" if handoff else "Select a Session:"
        )
        self._detached_use_candidate_button.setText(
            _CANDIDATE_BTN_HANDOFF if handoff else _CANDIDATE_BTN_DEFAULT
        )
        self._detached_candidate_list.clear()
        
        for candidate in candidates:
            # Format: "Session name - YYYY-MM-DD HH:MM"
            session_name = candidate.get('session_name', 'Unknown Session')
            start_time = candidate.get('start_time', '')
            display_text = f"{session_name} - {start_time}"
            self._detached_candidate_list.addItem(display_text)
        
        # Store candidates for later use
        self._current_candidates = candidates
        
        # Show the candidate group
        self._detached_candidate_group.setVisible(True)

    def _on_detached_candidate_selected(self, item):
        """Handle candidate selection in the detached window."""
        self._detached_use_candidate_button.setEnabled(True)

    def _on_detached_use_candidate(self):
        """Handle the Use Selected Session button in the detached window."""
        selected_index = self._detached_candidate_list.currentRow()
        
        if selected_index >= 0 and selected_index < len(self._current_candidates):
            selected_candidate = self._current_candidates[selected_index]
            selected_session_id = selected_candidate.get('session_id')
            
            # Retry the question with the selected session
            if selected_session_id and self._current_question:
                # Disable button during processing
                self._detached_use_candidate_button.setEnabled(False)
                self._add_message_to_conversation('assistant', "Thinking...")
                
                agent_id = self._detached_agent_combo.currentData()

                # The picker always re-asks in Specific Session against the
                # chosen session - both for the ambiguity flow and the BU090
                # Any Session -> detail handoff.
                QTimer.singleShot(50, lambda: self._run_detached_assistant_query(
                    question=self._current_question,
                    agent_id=agent_id,
                    explicit_scope="current_session",
                    active_session_id=None,  # Explicit session selected
                    selected_session_id=selected_session_id,
                    conversation_id=self._current_conversation_id
                ))
