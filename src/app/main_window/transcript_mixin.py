"""MainWindow transcript methods, moved verbatim from src/app/window.py (BU272)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, 
                                QHBoxLayout, QPushButton, QLabel, QStatusBar,
                                QMessageBox, QApplication, QListWidget, QGroupBox,
                                QListWidgetItem, QMenu, QTableWidget, QTableWidgetItem,
                                QHeaderView, QComboBox, QDialog, QTextBrowser, QScrollArea, 
                                QGridLayout, QTextEdit, QCheckBox,
                                QFrame, QAbstractItemView, QSplitter, QLineEdit, QCompleter,
                                QToolButton, QToolBar, QBoxLayout, QSizePolicy, QInputDialog,
                                QTabWidget, QButtonGroup, QGraphicsOpacityEffect, QFileDialog,
                                QProgressBar, QSpinBox, QKeySequenceEdit, QStackedWidget,
                                QStyledItemDelegate, QStyle)
from PySide6.QtCore import (Qt, QTimer, Slot, QThread, Signal,
                             QSize, QPoint, QRect, QStandardPaths, QModelIndex,
                             QPropertyAnimation, QEasingCurve, QObject, QEvent, QMimeData, QTranslator, QSignalBlocker)
from PySide6.QtGui import (QAction, QPixmap, QColor, QIcon, QShortcut, QKeySequence, QFont,
                           QFontMetrics, QStandardItem, QStandardItemModel)
from typing import Optional, Callable
from copy import copy
from dataclasses import dataclass
from functools import partial
from itertools import islice
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from ..templates_dialog import TemplateSessionManager, fill_template_combo
from ..documents_dialog import SessionDocumentsDialog
from ..action_items_dialog import ActionItemsDialog
from ..start_session_popover import StartSessionPopover, default_session_name
from ..pixel_theme import app_qss, asset_path
from .. import theme
from ... import model_manager, paths, preferences
from ..pixel_widgets import (
    PixelPanel, PixelSectionTitle, PixelButton, PixelToolButton, PixelScopePrompt,
    PixelFindBar, PixelCollapsibleSection, aligned_bubble, aligned_bubble_with_time,
    bubble_of_row, NAVY_INNER, PixelConversationDelegate, PixelChatInput,
    parse_summary_sections, pixel_mini_button, PixelSessionCard, pixel_filter_chip,
    pixel_group_header, transcript_gap_separator, pixel_empty_hint,
    PixelAnswerCard, PixelCandidateCard,
    pixel_spend_chip, pixel_rail_notice, pixel_group_label,
    format_answer_html, chat_markdown_to_html, PixelDropOverlay,
    PixelDocumentBadge, PixelDocumentsChip, REMOVED_DOCUMENT_LABEL,
    PixelTitleBar, PixelResizeFrame, set_accent, enable_native_snap, snap_overhang,
    PixelDueDateCard, PixelDueDateList, PixelSearchResultCard, search_snippet,
    corporate_button_qss,
)
from ...audio_capture.core import ChunkedAudioRecorder
from ...audio.importer import SUPPORTED_EXTENSIONS as UPLOAD_AUDIO_EXTENSIONS
from ...audio.session_audio import AUDIO_REMOVED
from ...transcription.engines import LanguageHintEngine, TranscriptText, get_engine
from ..settings_dialog import interface_text
from ...transcription.worker import TranscriptionWorker
from ...transcription.text_import import SUPPORTED_EXTENSIONS as UPLOAD_TRANSCRIPT_EXTENSIONS
from ..session import Session
from ..session_manager import PROCESSING_LIGHT, default_processing_mode, live_engine_preferences
from ...summarization import SummaryGenerator
from ...summarization.templates import load_sections, parse_custom_summary, parse_template_summary
from ...config import (ASSISTANT_AGENTS, SESSION, SCREENSHOT, ALLOWED_MODELS,
                      SESSION_DOCUMENTS, get_selected_model,
                      set_selected_model)
from ..chat_presentation import chat_font_css
from ...assistant.answer_modes import configured_evidence_presentation, stored_evidence_presentation
from ...assistant.screenshot_contract import parse_screenshot_refs
from ...assistant.document_contract import parse_document_refs
from ...assistant.session_documents import (
    attachment_extensions, extract_attachment, is_allowed_attachment,
)
from ...assistant.scope_offer import (
    format_scope_offer_prompt,
    decline_scope_offer as apply_scope_offer_decline,
)
from ..screenshot_viewer import ScreenshotViewer
from ..settings_dialog import (
    PixelToggle, SettingsDialog, TRANSCRIPTION_SERVICES, _SettingCard,
    apply_ai_preferences, on_battery,
)
from ...export import exporter
from ..calendar_dialog import DueDateSender
from ...calendar_sync.due_dates import parse_due_date_entries
from ..notepad import DEFAULT_HOTKEY, SessionGlobalHotkey, SessionNotepad
from ..study_dialog import StudyDialog, add_study_settings  # BU199
from ..companion import CompanionBridge, CompanionWindow  # BU223
from ..companion.window import ON_TOP_PREF as COMPANION_ON_TOP_PREF  # BU223
from ..companion.window import SESSION_START_WINDOW_PREF, STARTUP_WINDOW_PREF
from ...screenshots.hotkeys import ClipboardDeduper, is_reserved_by_windows, parse_hotkey
from ..workspace import WorkspaceNavigation, WorkspaceSidebar, semantic_icon
from ..ui_kit.editorial import ResponsiveActionRow, editorial_action, editorial_font
from ..workspace.docking import DockWorkspace
from ..workspace.folder_scope import FolderScopeAssistant, choose_folders
from ...assistant.service import AnswerResponse
from ...search.folders import folder_names, folder_session_ids, keyword_rows

from ..window import TRANSCRIPT_FILTERS, bubble_look, should_extend_group, speaker_layout  # defined in window.py before the mixins load

from .records import TranscriptRecord

logger = logging.getLogger("src.app.window")

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMessageBox = WindowName("QMessageBox")
QMenu = WindowName("QMenu")
QDialog = WindowName("QDialog")


class TranscriptMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _run_transcription(self, session_id: int, combo: Optional[QComboBox] = None,
                           on_done: Optional[Callable[[], None]] = None,
                           dialog: Optional[QDialog] = None,
                           on_transcribed: Optional[Callable[[], None]] = None):
        """Transcribe a session's audio that has no transcript yet, then index it.

        Runs on SessionManager's background job thread and returns at once -
        this used to load a Parakeet model and run inference synchronously on
        the UI thread. TranscriptionProcessor skips any chunk that already has
        a transcript row, so this stays cheap when live transcription already
        covered the session.

        Args:
            session_id: Session to transcribe.
            combo: Unused; kept for callers still passing it.
            on_done: Called on the UI thread after the built-in status/dialog
                handling, whether the job succeeded or failed (e.g. to refresh
                an All Sessions card).
            dialog: The All Sessions window, when started from there. Its
                progress bar then follows the job chunk by chunk and the
                card's Transcript chip stays busy across list reloads.
            on_transcribed: Called on the UI thread, before ``on_done``, only
                when the job succeeded and the session has transcripts.
        """
        def progress_ui(text, percent):
            try:
                dialog._busy_update(text, percent)
            except RuntimeError:  # window closed meanwhile
                pass

        def on_progress(finished, total):
            # Job thread. Chunks map onto 5-95% so the bar never looks done
            # (or untouched) before the job really ends.
            percent = 5 + 90 * finished / total if total else 95
            text = f"Transcribing chunk {finished}/{total}…" if total else "Transcribing…"
            self._post_to_ui(lambda: progress_ui(text, percent))

        if dialog is not None:
            dialog._mark_busy(session_id, 'transcript_chip', 'Transcribing')
            dialog._busy_begin("Transcribing…", 5)

        def done(outcome, error):
            def apply():
                if dialog is not None:
                    try:
                        dialog._clear_busy(session_id)
                        dialog._busy_end()
                    except RuntimeError:
                        pass
                if error is not None:
                    logger.error(f"Transcription failed: {error}")
                    self._on_status_update(f"Transcription failed: {error}", is_error=True)
                    QMessageBox.warning(self, 'Transcription Failed', str(error))
                elif outcome.get('has_transcripts'):
                    count = outcome.get('transcribed', 0)
                    self._on_status_update(
                        f"Transcribed {count} audio chunk(s)" if count else 'Already transcribed'
                    )
                else:
                    self._on_status_update('No audio files found to transcribe')
                self._refresh_session_completer()
                if on_transcribed and error is None and outcome.get('has_transcripts'):
                    on_transcribed()
                if on_done:
                    on_done()
            self._post_to_ui(apply)

        self.session_manager.submit_job(
            f'transcribe session {session_id}',
            lambda: self.session_manager.transcribe_session(
                session_id, progress=on_progress if dialog is not None else None),
            done,
        )

    def _on_live_transcription_toggled(self, checked):
        """Handle live transcription toggle from menu."""
        self.live_transcription_action.setChecked(checked)
        self._save_preferences()

    def _restore_transcription_filter(self, prefs: dict):
        """Restore the transcript source filter ('all' / 'mic' / 'system')."""
        stored = prefs.get('transcription_filter')
        self._transcription_filter = stored if stored in TRANSCRIPT_FILTERS else 'all'

    def _save_transcription_filter(self):
        if self._transcription_filter in TRANSCRIPT_FILTERS:  # not a session's speaker
            self._update_preferences({'transcription_filter': self._transcription_filter})

    def _build_transcripts_panel(self) -> QWidget:
        """Build the right transcripts panel."""
        panel = PixelPanel()
        panel.setMinimumWidth(300)
        panel.setMaximumWidth(16777215)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(theme.px('sm', 10), theme.px('sm', 10), theme.px('sm', 10), theme.px('sm', 10))
        layout.setSpacing(theme.px('sm', 10))

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        top.addStretch()
        self.transcript_filter_button = PixelToolButton(compact=True)
        self.transcript_filter_button.setIcon(self._make_icon("icon_filter_smooth.svg"))
        self.transcript_filter_button.setToolTip("Cycle transcript filter")
        self.transcript_filter_button.setProperty("quietDisabled", True)
        self.transcript_filter_button.clicked.connect(self._cycle_transcription_filter)
        top.addWidget(self.transcript_filter_button)

        self.download_transcript_button = PixelToolButton(compact=True)
        self.download_transcript_button.setIcon(self._make_icon("icon_download_smooth.svg"))
        self.download_transcript_button.setToolTip("Download transcript")
        self.download_transcript_button.clicked.connect(self._on_download_transcripts)
        top.addWidget(self.download_transcript_button)

        self.detach_transcription_button = PixelToolButton(compact=True)
        self.detach_transcription_button.setIcon(self._make_icon("icon_detach_smooth.svg"))
        self.detach_transcription_button.setToolTip("Open the transcript in the companion window")
        self.detach_transcription_button.clicked.connect(lambda: self._open_companion(view='transcript'))
        top.addWidget(self.detach_transcription_button)
        layout.addLayout(top)

        # BU138: shown only while an inserted transcript is displayed.
        self._inserted_transcript_caption = self._make_inserted_caption(Qt.AlignCenter)
        layout.addWidget(self._inserted_transcript_caption)

        self._dock_playback = self._create_session_playback()
        layout.addWidget(self._dock_playback)

        transcription_view = self._create_transcription_view()
        self._notes_tabs = self._add_transcript_tabs(layout, transcription_view)
        self._notes_tabs.tabBar().hide()
        if not theme.is_pixel():
            self._notes_tabs.setStyleSheet(f"QTabWidget::pane {{ border: 0; background: {theme.semantic('canvas')}; }}")
        return panel

    def _add_transcript_tabs(self, layout, transcript):
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        tabs = QTabWidget()
        tabs.setTabBarAutoHide(True)
        tabs.addTab(transcript, "Transcript")
        splitter.addWidget(tabs)
        layout.addWidget(splitter, 1)
        return tabs

    def _cycle_transcription_filter(self):
        """Show a dropdown menu with transcript filter options."""
        if not hasattr(self, '_transcription_filter_combo'):
            return
        
        # Create the menu if it doesn't exist
        menu = QMenu(self.transcript_filter_button)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {_C.BLUE_850_C};
                border: 2px solid {_C.SKY_550_B};
                color: {_C.WHITE_A};
                padding: 4px;
            }}
            QMenu::item:selected {{
                background-color: {_C.SKY_550_B};
            }}
            QMenu::indicator {{
                width: 14px;
                height: 14px;
            }}
        """)
        
        self._add_filter_actions(menu, self._transcription_filter_combo, self._transcription_filter)

        # Show menu below the button
        menu.exec(self.transcript_filter_button.mapToGlobal(
            QPoint(0, self.transcript_filter_button.height())))

    def _transcript_filter_options(self) -> list:
        """(value, label) of the filters for the transcript on screen: All plus
        each speaker while it is diarized (BU168), else All / Mic / System."""
        if self._speaker_layout:
            return [('all', 'All')] + [(f'speaker:{n}', bubble_look('mic', n, self._speaker_layout)[0])
                                       for n in self._speaker_layout['speakers']]
        return [('all', 'All'), ('mic', 'Mic'), ('system', 'System')]

    def _sync_transcript_filter_options(self):
        """Refill the filter combo for the transcript on screen; a filter
        that no longer applies (diarization switched) goes back to All."""
        options = self._transcript_filter_options()
        if self._transcription_filter not in [value for value, _label in options]:
            self._transcription_filter = 'all'
        main = getattr(self, '_transcription_filter_combo', None)
        for combo in (main,):
            if combo is None:
                continue
            current = self._transcription_filter if combo is main else combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for value, label in options:
                combo.addItem(label, value)
            combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)

    def _create_transcription_view(self) -> QWidget:
        """Create the right-panel pixel transcript stream."""
        wrapper = PixelPanel(inner=True)
        wrapper.set_flat(not theme.is_pixel())  # BU157: flush on the canvas
        wrapper.setObjectName("TranscriptViewport")
        wrapper_layout = QVBoxLayout(wrapper)
        # Keep the scroll area inside PixelPanel's painted border (drawn at
        # rect.adjusted(2, 2, -3, -3) with a 2px pen); with zero margins a
        # bubble scrolled past the top/bottom was drawn over the frame.
        wrapper_layout.setContentsMargins(4, 4, theme.px('xs', 5), theme.px('xs', 5))
        wrapper_layout.setSpacing(0)

        self._transcription_filter_combo = QComboBox()
        self._transcription_filter_combo.addItem("All", "all")
        self._transcription_filter_combo.addItem("Mic", "mic")
        self._transcription_filter_combo.addItem("System", "system")
        self._transcription_filter_combo.currentIndexChanged.connect(self._on_transcription_filter_changed)
        self._transcription_filter_combo.setVisible(False)
        # BU119: the combo starts on whatever filter was restored, not on "All".
        stored_index = self._transcription_filter_combo.findData(self._transcription_filter)
        if stored_index > 0:
            self._transcription_filter_combo.setCurrentIndex(stored_index)

        self._transcription_scroll_area = QScrollArea()
        self._transcription_scroll_area.setWidgetResizable(True)
        self._transcription_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._transcription_scroll_area.verticalScrollBar().valueChanged.connect(
            self._on_transcription_scroll_changed
        )
        self._transcription_scroll_area.verticalScrollBar().rangeChanged.connect(
            self._on_transcription_range_changed
        )

        self._transcription_container = QWidget()
        self._transcription_scroll_area.setWidget(self._transcription_container)

        self._transcription_layout = QVBoxLayout(self._transcription_container)
        self._transcription_layout.setSpacing(theme.px('md', 18))
        self._transcription_layout.setContentsMargins(theme.px('md', 12), theme.px('md', 14), theme.px('md', 12), theme.px('md', 14))
        self._transcription_layout.addStretch()

        if not theme.is_pixel():
            canvas = theme.semantic('canvas')
            self._transcription_scroll_area.setStyleSheet(f"QScrollArea {{ background: {canvas}; border: none; }}")
            self._transcription_scroll_area.viewport().setStyleSheet(f"background: {canvas};")
            self._transcription_container.setStyleSheet(f"background: {canvas};")
        from ..workspace.transcript import SavedTranscript

        self._saved_transcript = SavedTranscript(self._dock_playback, wrapper)
        self._saved_transcript.hide()
        self._transcript_message = QLabel()
        self._transcript_message.setWordWrap(True)
        self._transcript_message.hide()
        wrapper_layout.addWidget(self._transcript_message)
        wrapper_layout.addWidget(self._transcription_filter_combo)
        wrapper_layout.addWidget(self._saved_transcript, 1)
        wrapper_layout.addWidget(self._transcription_scroll_area, 1)
        return wrapper

    def add_transcription_to_view(self, text: str, source: str, timestamp: str = '',
                                   start_dt=None, end_dt=None, animate: bool = True,
                                   speaker: Optional[int] = None,
                                   speaker_session_id: Optional[int] = None,
                                   playback_session_id: Optional[int] = None,
                                   audio_file: str = ""):
        """Add a transcription chunk to the pixel transcript window.

        Grouped per source (BU103): consecutive chunks with no real pause
        between them extend the source's currently open bubble instead of
        starting a new one, so a continuous stretch of talk reads as one
        growing bubble with a single ``HH:MM`` timestamp. ``start_dt``/
        ``end_dt`` (datetimes) drive that decision when provided; without
        them (unknown timing) every chunk starts its own bubble, as before.

        Args:
            animate: Play the fade-in on a freshly inserted bubble. Loading a
                past session replays its whole transcript at once through
                this method (see _load_transcripts_for_session) and passes
                False, so opening a long session doesn't fire one
                QPropertyAnimation per historical line.
            speaker: Diarized row (BU168): "Speaker N" replaces Mic / System,
                and only consecutive turns of one speaker share a bubble.
        """
        key = f'speaker:{speaker}' if speaker else source
        group = self._transcript_groups.get(key)
        now = datetime.now()

        if should_extend_group(group, start_dt, end_dt):
            # No fade here: this row's bubble is actively resizing (growing
            # taller as text wraps), and re-triggering a QGraphicsOpacityEffect
            # on a widget mid-resize - especially while it's scrolled out of
            # the viewport - corrupted its rendering. Only a freshly inserted
            # bubble (below, whose size is settled before the fade starts)
            # gets the fade-in.
            bubble = group['bubble']
            bubble.append_text(text)
            merged_find_text = f"{group['row'].property('find_text')} {text}"
            group['row'].setProperty('find_text', merged_find_text)
            group['last_end'] = end_dt
            return group['row']

        if start_dt is not None:
            bubble_time = start_dt.strftime('%H:%M')
        elif timestamp:
            bubble_time = timestamp[:5]
        else:
            bubble_time = ''
        display_source, align, variant, tag = bubble_look(source, speaker, self._speaker_layout)
        display_text = text if tag else f"{display_source}: {text}"
        if not theme.is_pixel() and isinstance(getattr(self, 'dock_workspace', None), DockWorkspace):
            align, variant = 'left', 'plain'

        editable_speaker = tag is not None and speaker_session_id is not None
        row = aligned_bubble_with_time(
            display_text, variant=variant, align=align, max_width=250, time_text=bubble_time,
            tag=None if editable_speaker else tag,
        )
        if editable_speaker:
            self._add_speaker_label(row, speaker_session_id, speaker, tag[0], align)
        player = getattr(self, '_dock_playback', None)
        if player is not None and playback_session_id is not None and start_dt is not None:
            self._attach_transcript_play_action(row, player, playback_session_id,
                                                start_dt, audio_file)
        row.setProperty('source', key)
        row.setProperty('find_text', f"{display_source}: {text}")
        row.setToolTip(timestamp or '')

        if self._transcription_filter not in ('all', key):
            row.hide()

        # Sticking to the bottom (or not) is handled by _on_transcription_range_changed,
        # which reacts once the scroll area's content has actually finished resizing
        # for this new bubble - inserting here is enough to trigger it.
        self._transcription_layout.insertWidget(
            self._transcription_layout.count() - 1,
            row
        )

        self._prepare_reading_row(row, 'assistant', transcript=True)
        if speaker:
            self._transcript_groups.clear()  # the next speaker closes this bubble
        self._transcript_groups[key] = {
            'row': row,
            'bubble': bubble_of_row(row),
            'start_dt': start_dt or now,
            'last_end': end_dt or now,
        }
        if animate:
            self._play_transcript_fade(row)
        return row

    def _attach_transcript_play_action(self, row, player, session_id, start, chunk):
        time_row = row.layout().itemAt(0).layout()
        if time_row is None:
            return
        time_label = time_row.itemAt(0).widget() or time_row.itemAt(1).widget()
        timestamp = start.timestamp()
        button = QToolButton(row)
        button.setObjectName("TranscriptPlayTimestamp")
        button.setFont(time_label.font())
        button.setText(f"▶  {start:%H:%M:%S}")
        label = f"Play from {start:%H:%M:%S}"
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setFocusPolicy(Qt.StrongFocus)
        color = theme.hex(_C.BLUE_150) if theme.is_pixel() else theme.semantic("focus")
        hover = theme.hex(_C.BLUE_600_A) if theme.is_pixel() else theme.semantic("hover")
        button.setStyleSheet(theme.NATIVE_QSS + f"""
            QToolButton#TranscriptPlayTimestamp {{
                color: {color}; background: transparent; border: 1px solid transparent;
                border-radius: 4px; padding: 0 3px;
            }}
            QToolButton#TranscriptPlayTimestamp:hover {{ background: {hover}; }}
            QToolButton#TranscriptPlayTimestamp:focus {{ border-color: {color}; }}
            QToolButton#TranscriptPlayTimestamp:disabled {{ color: {hover}; }}
        """)
        button.setFixedSize(max(105, button.sizeHint().width() + 9), 22)
        button.setEnabled(player.seek.isEnabled())
        player.availableChanged.connect(button.setEnabled)
        button.clicked.connect(lambda: player.play_timestamp(timestamp, chunk)
                               if player.session_id == session_id else None)
        time_row.replaceWidget(time_label, button)
        time_label.hide()
        time_label.deleteLater()

    def _play_transcript_fade(self, row: QWidget):
        """Brief opacity fade-in on a freshly inserted bubble row (BU103).

        The QGraphicsOpacityEffect is removed again as soon as the animation
        finishes, rather than left attached: leaving it on the row meant any
        *later* resize of that same row (the bubble growing via
        ``append_text``) still ran through a graphics effect that was never
        re-triggered for the new size, which corrupted the row's rendering
        when it happened off-screen (scrolled out of the viewport). With the
        effect removed right after use, a later append resizes a perfectly
        plain widget.
        """
        effect = QGraphicsOpacityEffect(row)
        effect.setOpacity(0.35)
        row.setGraphicsEffect(effect)

        anim = QPropertyAnimation(effect, b"opacity", row)
        anim.setDuration(200)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def _cleanup():
            if row.graphicsEffect() is effect:
                row.setGraphicsEffect(None)
            row.setProperty('_fade_anim', None)

        anim.finished.connect(_cleanup)
        row.setProperty('_fade_anim', anim)  # keep a live reference while running
        anim.start()

    def _on_transcription_scroll_changed(self, value: int):
        """Track whether the transcript stream is scrolled to the bottom.

        Updates _transcription_autoscroll live as the user scrolls, so new
        transcripts only auto-follow once the user is actually back at the
        bottom - scrolling up stops the auto-follow, and it resumes as soon
        as they scroll back down themselves.
        """
        scroll_bar = self._transcription_scroll_area.verticalScrollBar()
        self._transcription_autoscroll = (scroll_bar.maximum() - value) <= 40

    def _on_transcription_range_changed(self, minimum: int, maximum: int):
        """Keep the transcript stream pinned to the bottom while auto-follow is on.

        Fires whenever the scroll content's height actually changes (new bubble
        added, filter toggled, etc.) - including any later pass where a bubble's
        wrapped text grows its final height - so the view always lands on the
        true last message instead of snapping early to a not-yet-final maximum.
        """
        if self._transcription_autoscroll:
            self._transcription_scroll_area.verticalScrollBar().setValue(maximum)

    def _sync_inserted_transcript_chrome(self):
        """Show the "Inserted Transcript" caption and switch the filter off
        while an inserted transcript is displayed (BU138)."""
        inserted = self._displaying_inserted_transcript
        caption = getattr(self, '_inserted_transcript_caption', None)
        if caption is not None:
            caption.setVisible(inserted)
        button = getattr(self, 'transcript_filter_button', None)
        if button is not None:
            button.setEnabled(not inserted)
            button.setToolTip(
                "Not available for inserted transcripts" if inserted else "Cycle transcript filter")

    def _clear_transcript_rows(self):
        if getattr(self, '_find_bar_pane', None) == "right":
            self._clear_find_highlight()
        self._transcript_groups = {}
        if getattr(self, '_transcription_layout', None) is not None:
            while self._transcription_layout.count() > 1:
                row = self._transcription_layout.takeAt(0).widget()
                row.hide()
                row.deleteLater()

    def _clear_transcription_view(self):
        """Clear the transcript and invalidate any queued session read."""
        self._pending_transcript_hit = None
        request = getattr(self, '_transcript_request', None)
        if request is not None:
            request.set()
            self._transcript_request = None
        self._transcript_records = []
        self._saved_transcript_indices = None
        self._viewing_historical_transcripts = False
        self._displaying_inserted_transcript = False
        self._sync_inserted_transcript_chrome()
        self._transcription_autoscroll = True
        if hasattr(self, '_saved_transcript'):
            self._saved_transcript.hide()
            self._saved_transcript.set_lines(None, ())
            self._transcription_scroll_area.show()
        if hasattr(self, '_transcript_message'):
            self._transcript_message.hide()
        if getattr(self, '_speaker_layout', None) is not None:
            self._speaker_layout = None
            self._sync_transcript_filter_options()
        self._clear_transcript_rows()

    @staticmethod
    def _chat_bubble_width(role: str) -> int:
        if theme.is_pixel():
            return 400
        return 460 if role == 'user' else 720

    def _on_transcription_filter_changed(self, index: int):
        """Handle the transcription filter selection change.
        
        Args:
            index: The index of the selected filter option
        """
        # Get the selected filter value from combo box
        filter_value = self._transcription_filter_combo.currentData()
        self._transcription_filter = filter_value
        self._save_transcription_filter()  # BU119

        # Update visibility of all transcription bubbles
        self._update_transcription_filter()

    def _update_transcription_filter(self):
        """Update the visibility of transcriptions based on the current filter."""
        if not hasattr(self, '_transcription_layout') or not self._transcription_layout:
            return
        
        if getattr(self, '_saved_transcript_indices', None) is not None:
            self._show_saved_transcript()
            if getattr(self, '_find_bar_pane', None) == 'right':
                self._on_find_query_changed(self._find_bar.query_text())
            return

        # Iterate through all transcription bubble widgets
        # The last item is the stretch, so we iterate up to count - 1
        for i in range(self._transcription_layout.count() - 1):
            item = self._transcription_layout.itemAt(i)
            if item and item.widget():
                bubble_frame = item.widget()
                # Get the source stored in the bubble
                source = bubble_frame.property('source')
                
                # Show or hide based on filter
                bubble_frame.setVisible(self._transcription_filter in ('all', source))

    def _load_session_transcripts_for_current_session(self, allow_live: bool = False):
        """Load transcripts from the current/active session.
        
        Args:
            allow_live: If True, allow live transcriptions to be shown
        """
        try:
            # Selected session from UI first, then the active/recording one.
            session_id = self._current_display_session_id()

            if session_id is not None:
                self._load_transcripts_for_session(session_id, allow_live=allow_live)
                logger.info(f"Loaded transcripts for current session: {session_id}")
            else:
                self._on_status_update("No session selected or active")
        except Exception as e:
            logger.error(f"Failed to load transcripts for current session: {e}")

    def _load_transcripts_for_session(self, session_id: int, allow_live: bool = False):
        """Prepare saved transcript data on the job thread."""
        self._clear_transcription_view()
        active = self.session_manager.get_active_session()
        live = allow_live and active is not None and active.id == session_id
        self._viewing_historical_transcripts = not live
        db = self.session_manager.db
        request = self._transcript_request = Event()

        def load():
            if request.is_set():
                return None
            inserted = db.is_inserted_transcript(session_id)
            transcripts = db.get_transcripts(session_id)
            if request.is_set():
                return None
            self._mark_suggested_voices(session_id, transcripts)
            speakers = speaker_layout(transcripts)
            records = []
            for transcript in transcripts:
                if request.is_set():
                    return None
                text = transcript.get('text')
                if not text:
                    continue
                if inserted:
                    records.append(TranscriptRecord(text, 'inserted', None, None,
                                                    transcript.get('id'), text))
                    continue

                source = transcript.get('source', 'microphone')
                if source == 'microphone':
                    source = 'mic'
                timestamp = transcript.get('timestamp')
                start, end, time_text = None, None, ''
                if timestamp:
                    try:
                        start = datetime.fromtimestamp(timestamp)
                        time_text = start.strftime('%H:%M:%S')
                    except (TypeError, ValueError, OverflowError, OSError):
                        time_text = str(timestamp)
                speaker = transcript.get('speaker')
                if start:
                    if live:
                        end = start + timedelta(seconds=ChunkedAudioRecorder.CHUNK_DURATION)
                    if transcript.get('end_timestamp'):
                        end = datetime.fromtimestamp(transcript['end_timestamp'])
                label = bubble_look(source, speaker, speakers)[0]
                display = f"[{time_text}] {label}: {text}" if time_text else f"{label}: {text}"
                records.append(TranscriptRecord(
                    text, source, start, end, transcript.get('id'), display, speaker,
                    session_id if speaker else None, transcript.get('audio_file') or '', time_text))
            return inserted, speakers, records

        def loaded(result, error):
            if request.is_set() or self._transcript_request is not request:
                return
            self._transcript_request = None
            self._transcript_message.hide()
            if error:
                logger.error("Failed to load transcripts for session %s: %s", session_id, error)
                self._transcript_message.setText("Could not load transcript. Select the session again to retry.")
                self._transcript_message.show()
                return
            inserted, speakers, records = result
            self._displaying_inserted_transcript = inserted
            self._sync_inserted_transcript_chrome()
            self._speaker_layout = speakers
            self._sync_transcript_filter_options()
            self._transcript_records = records
            self._transcription_autoscroll = live
            self._transcript_render_session = session_id
            if not live and records and hasattr(self, '_saved_transcript'):
                self._show_saved_transcript()
            else:
                for record in records:
                    self._render_transcript_record(record, session_id)
            pending_hit = getattr(self, '_pending_transcript_hit', None)
            if pending_hit and pending_hit[0] is request:
                self._pending_transcript_hit = None
                self._focus_transcript_hit(*pending_hit[1:])

        if live or not hasattr(self.session_manager, 'submit_job'):
            try:
                result = load()
            except Exception as error:
                loaded(None, error)
            else:
                loaded(result, None)
        else:
            self._transcript_message.setText("Loading transcript…")
            self._transcript_message.show()
            self._run_document_job(load, loaded)

    def _render_transcript_record(self, record, session_id):
        if record.source == 'inserted':
            return self._add_inserted_paragraph_to_view(record.text)
        return self.add_transcription_to_view(
            record.text, record.source, record.timestamp_text, start_dt=record.start_dt,
            end_dt=record.end_dt, animate=False, speaker=record.speaker,
            speaker_session_id=record.speaker_session_id, playback_session_id=session_id,
            audio_file=record.audio_file)

    def _show_saved_transcript(self):
        self._saved_transcript_indices = [
            i for i, record in enumerate(self._transcript_records)
            if self._displaying_inserted_transcript or self._transcription_filter in (
                'all', f'speaker:{record.speaker}' if record.speaker else record.source)
        ]
        from ..workspace.transcript import TranscriptLine

        sid = self._transcript_render_session
        row = self.session_manager.db.get_session(sid) or {}
        lines = []
        for index in self._saved_transcript_indices:
            record = self._transcript_records[index]
            speaker = "" if record.source == 'inserted' else bubble_look(
                record.source, record.speaker, self._speaker_layout)[0]
            lines.append(TranscriptLine(
                record.text, record.timestamp_text,
                record.start_dt.timestamp() if record.start_dt else None,
                record.end_dt.timestamp() if record.end_dt else None,
                record.audio_file, speaker, record.speaker))
        self._saved_transcript.set_lines(
            sid, lines, playback_links=row.get('origin') != 'text' and not row.get('audio_removed_at'),
            rename=self._rename_speaker)
        self._transcription_scroll_area.hide()
        self._saved_transcript.show()
        self._transcript_message.setText("No matching entries")
        self._transcript_message.setVisible(not lines)

    def _add_speaker_label(self, row, session_id, speaker, name, align):
        label = QPushButton(name.replace("&", "&&"))
        label.setFlat(True)
        label.setCursor(Qt.PointingHandCursor)
        label.setToolTip("Rename speaker for this session")
        label.setAccessibleName(f"Rename speaker {name}")
        row.layout().insertWidget(row.layout().count() - 1, label, 0,
                                  Qt.AlignRight if align == "right" else Qt.AlignLeft)
        label.clicked.connect(lambda: self._rename_speaker(session_id, speaker, name))

    def _rename_speaker(self, session_id: int, speaker: int, current_name: str):
        if session_id is None:
            return
        from ...diarization import voiceprints
        current_name = current_name.removesuffix(voiceprints.SUGGESTED_SUFFIX)
        db = self.session_manager.db
        dialog = QInputDialog(self)
        dialog.setWindowTitle("Rename speaker")
        dialog.setLabelText("Enter a name to use throughout this session.")
        dialog.setTextValue(current_name)
        if self._get_preference("suggest_speaker_names", True):
            try:
                names = db.suggest_speaker_names(session_id)
                completer = QCompleter(names, dialog)
                completer.setCaseSensitivity(Qt.CaseInsensitive)
                dialog.findChild(QLineEdit).setCompleter(completer)
            except Exception:
                logger.exception("Could not load speaker name suggestions")
        if dialog.exec() != QDialog.Accepted:
            return
        name = dialog.textValue().strip()
        if not name:
            self._on_status_update("Enter a name to rename this speaker.", is_error=True)
            return

        def save():
            db.set_speaker_name(session_id, speaker, name)
            if voiceprints.preferences()[0]:  # BU197: learn this voice (local only)
                try:
                    voiceprints.VoiceStore().confirm(session_id, speaker, name)
                except Exception:
                    logger.exception("Could not remember this voice")
            return True

        self._queue_speaker_name_change(session_id, save)

    def _queue_speaker_name_change(self, session_id: int, save):
        from ...rag.indexer import index_session_content

        def update():
            if not save():
                return None
            return index_session_content(self.session_manager.db, session_id, force=True)

        def apply(indexed, error):
            if error:
                logger.error("Speaker naming failed for session %s: %s", session_id, error)
                self._on_status_update("Could not save the speaker name. Try Rename speaker again.",
                                       is_error=True)
                return
            if indexed is None:
                return
            self._after_diarization_switch(session_id)
            if indexed:
                self._on_status_update("Speaker name updated.")
            else:
                self._on_status_update(
                    "Speaker name saved. Use Rename speaker again to retry updating search.",
                    is_error=True)

        self.session_manager.submit_job(
            "update speaker name", update,
            lambda result, error: self._post_to_ui(lambda: apply(result, error)))

    def _resolve_transcript_session_name(self) -> str:
        """Resolve a filesystem-safe session name for the current transcript view."""
        session_name = None
        try:
            if self._selected_session_id is not None:
                session = self.session_manager.db.get_session(self._selected_session_id)
                if session:
                    session_name = session.get('name')
            elif self.session_manager:
                active_session = self.session_manager.get_active_session()
                if active_session:
                    session_name = active_session.name
        except Exception as e:
            logger.error(f"Failed to resolve session name for transcript download: {e}")

        session_name = session_name or "session"
        safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in session_name)
        return safe_name or "session"

    def _on_download_transcripts(self):
        """Save the currently displayed transcript stream to a .txt file in Downloads."""
        if not self._transcription_history:
            self._on_status_update("No transcripts to download")
            return

        try:
            from datetime import datetime

            downloads_dir = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
            if not downloads_dir:
                self._on_status_update("Could not find Downloads folder", is_error=True)
                return

            session_name = self._resolve_transcript_session_name()
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"chronicle_transcript_{session_name}_{timestamp}.txt"
            file_path = os.path.join(downloads_dir, filename)

            # Inserted transcripts export the paragraphs as-is, blank line between.
            separator = "\n\n" if self._displaying_inserted_transcript else "\n"
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(separator.join(self._transcription_history))

            self._on_status_update(f"Transcript downloaded: {filename}")
        except Exception as e:
            logger.error(f"Failed to download transcript: {e}")
            self._on_status_update(f"Failed to download transcript: {str(e)}", is_error=True)

    def _notify_transcript_ready(self, session_id: int):
        """Desktop notification once a Light session is transcribed (BU180)."""
        from PySide6.QtWidgets import QSystemTrayIcon
        try:
            row = self.session_manager.db.get_session(session_id) or {}
        except Exception:  # noqa: BLE001
            row = {}
        message = f"The transcript of '{row.get('name') or f'session {session_id}'}' is ready."
        QApplication.alert(self)
        tray = self._init_chronicle_tray()
        if tray is not None:
            tray.showMessage('Transcript ready', message, QSystemTrayIcon.Information, 8000)

    def _on_live_transcription(self, result: dict):
        """Handle live transcription results from the session manager.

        Args:
            result: Dictionary with keys: text, source, timestamp_start,
                timestamp_end, session_id

        Thread-safe: hops onto the UI thread via the `_live_transcription_ready`
        signal (queued across threads by Qt).

        Live transcription now runs on a queue that can lag behind by a few
        chunks (see TranscriptionWorker) rather than inline with capture, so a
        result reaching here can belong to a session the user has since
        stopped and moved away from - most commonly the tail end of a session
        arriving just after Stop, once the user has already started or opened
        a different one. session_id (present on every result since the perf
        rework) is checked against what's actually on screen so a straggler
        never gets appended to the wrong session's view.
        """
        # BU223: the companion follows the live session whatever is displayed.
        self._feed_companion(result)

        # Skip if we're viewing historical transcripts (not live)
        if self._viewing_historical_transcripts:
            return

        result_session_id = result.get('session_id')
        if result_session_id is not None and result_session_id != self._current_display_session_id():
            return

        try:
            text = result.get('text', '')
            source = result.get('source', 'unknown')
            timestamp_start = result.get('timestamp_start', result.get('timestamp', '')) or ''
            timestamp_end = result.get('timestamp_end', '') or ''

            if not text:
                return

            # text, source, timestamp_start and timestamp_end are carried
            # through as-is (rather than pre-formatted into one display
            # string) so the grouping logic in add_transcription_to_view can
            # compare timestamp_end/timestamp_start across chunks to detect
            # pauses.
            self._live_transcription_ready.emit(
                text, source, str(timestamp_start), str(timestamp_end)
            )

        except Exception as e:
            logger.error(f"Failed to display live transcription: {e}")

    def _update_cloud_transcription_indicator(self):
        providers = self.session_manager.cloud_transcription_providers()
        if providers:
            message = "Cloud transcription sends audio to " + ", ".join(sorted(providers))
            self._cloud_transcription_icon.setToolTip(message)
            self._cloud_transcription_icon.setAccessibleName(message)
        self._cloud_transcription_icon.setVisible(bool(providers))

    def _process_transcription(self, session):
        """Process transcriptions after session stops."""
        print(f"[DEBUG] _process_transcription called with session: {session}")
        try:
            # Show status before processing
            self._on_status_update('Processing transcriptions...')
            QApplication.processEvents()
            print("[DEBUG] Set status to Processing transcriptions...")
            
            results = self.session_manager.process_transcriptions(session)
            
            # Update UI
            self._update_ui_state()
            
            # Generate summary
            self._on_status_update('Generating summary...')
            QApplication.processEvents()
            
            try:
                # Get transcripts from database
                # Ensure db is connected
                transcripts = []
                if session.db is None:
                    logger.error("session.db is None")
                elif session.db.connection is None:
                    logger.info("Database not connected, connecting...")
                    session.db.connect()
                    transcripts = session.db.get_transcripts(session.id)
                else:
                    transcripts = session.db.get_transcripts(session.id)
                
                if transcripts:
                    # Combine all transcript text
                    full_transcript = ' '.join(
                        t.get('text', '') for t in transcripts if t.get('text')
                    )
                    
                    if full_transcript.strip():
                        # Create summary generator (reads API key from .env)
                        summary_gen = SummaryGenerator(db=session.db)
                        
                        # Generate and store summary
                        summary_result = summary_gen.generate_and_store(
                            transcript=full_transcript,
                            session_id=session.id,
                            summary_type='full'
                        )
                        
                        summary_content = summary_result.get('content', '')
                        logger.info(f"Summary generated for session {session.id}")
                        
                        # Update summary status in database
                        self.session_manager.db.update_session(session.id, summary_status='summarized')
                    else:
                        summary_content = None
                        logger.warning(f"No transcript text found for session {session.id}")
                else:
                    summary_content = None
                    logger.warning(f"No transcripts found for session {session.id}")
                    
            except Exception as e:
                logger.error(f"Summary generation failed: {str(e)}")
                import traceback
                logger.error(traceback.format_exc())
                summary_content = None
            
            # Update status to show session finished
            self._on_status_update('Session complete')
            
            # Reload sessions to show updated status
            self._refresh_session_completer()
            
            # Show completion message
            mic_count = len(results.get('microphone', []))
            sys_count = len(results.get('system', []))
            
            msg = f'Session saved successfully.\n\n'
            msg += f'Microphone transcriptions: {mic_count}\n'
            msg += f'System audio transcriptions: {sys_count}\n'
            
            if summary_content:
                msg += f'\nSummary: Generated'
            else:
                msg += f'\nSummary: Not available'
            
            QMessageBox.information(
                self, 
                'Session Complete',
                msg
            )
            
        except Exception as e:
            QMessageBox.warning(self, 'Warning', f'Transcription failed: {str(e)}')
            self._update_ui_state()

    def _open_transcript_hit(self, session_id: int, hit_text: str, query: str):
        """Open a transcript search hit: load its session, then land the
        transcripts pane's find bar on the matching line.

        The find bar comes up pre-filled with the query, so ▲/▼ step through
        the session's other hits from there.
        """
        # A highlight left on a row that the reload is about to delete.
        self._close_find_bar()
        if hasattr(self, 'sessions_explorer') and self._workspace_name == 'sessions':
            self.sessions_explorer._opened_session = True
            self._show_workspace('chat')
        self._select_session_by_id(session_id)
        if hasattr(self, 'dock_workspace') and 'Transcript' not in self.dock_workspace.views:
            self.dock_workspace.arrange('Transcript', 'right')
        # Wait for the Search dialog to finish closing: focus returning to the
        # main window would otherwise move the active pane, and the find bar
        # closes whenever the active pane leaves it.
        QTimer.singleShot(80, lambda: self._focus_transcript_hit(hit_text, query))

    def _focus_transcript_hit(self, hit_text: str, query: str):
        request = getattr(self, '_transcript_request', None)
        if request is not None:
            self._pending_transcript_hit = (request, hit_text, query)
            return
        if not self.right_shell.isVisible():
            self._on_status_update("Session opened - maximize the window to see the matching transcript line")
            return
        self._set_active_pane("right")
        self._open_find_bar()
        self._find_bar.set_query_text(query)
        # Stop following the live tail, or the next layout pass would pull
        # the stream back down to the newest line.
        self._transcription_autoscroll = False
        self._on_find_query_changed(query)

        needle = " ".join((hit_text or "").split()).lower()
        if not needle:
            return
        texts = self._find_right_texts()
        target = next(
            (i for i, text in enumerate(texts)
             if needle in " ".join(text.split()).lower()),
            None,
        )
        if target in self._find.matches and self._find.current() != target:
            self._clear_find_highlight()
            self._find.cursor = self._find.matches.index(target)
            self._apply_find_current()
            self._find_bar.set_match_count(*self._find.match_label())
