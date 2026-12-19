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

from .templates_dialog import TemplateSessionManager, fill_template_combo
from .documents_dialog import SessionDocumentsDialog
from .action_items_dialog import ActionItemsDialog
from .start_session_popover import StartSessionPopover, default_session_name
from .pixel_theme import app_qss, asset_path
from . import theme
from .. import model_manager, paths, preferences
from .pixel_widgets import (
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
from ..audio_capture.core import ChunkedAudioRecorder
from ..audio.importer import SUPPORTED_EXTENSIONS as UPLOAD_AUDIO_EXTENSIONS
from ..audio.session_audio import AUDIO_REMOVED
from ..transcription.engines import LanguageHintEngine, TranscriptText, get_engine
from .settings_dialog import interface_text
from ..transcription.worker import TranscriptionWorker
from ..transcription.text_import import SUPPORTED_EXTENSIONS as UPLOAD_TRANSCRIPT_EXTENSIONS
from .session import Session
from .session_manager import PROCESSING_LIGHT, default_processing_mode, live_engine_preferences
from ..summarization import SummaryGenerator
from ..summarization.templates import load_sections, parse_custom_summary, parse_template_summary
from ..config import (ASSISTANT_AGENTS, SESSION, SCREENSHOT, ALLOWED_MODELS,
                      SESSION_DOCUMENTS, get_selected_model,
                      set_selected_model)
from .chat_presentation import chat_font_css
from ..assistant.answer_modes import configured_evidence_presentation, stored_evidence_presentation
from ..assistant.screenshot_contract import parse_screenshot_refs
from ..assistant.document_contract import parse_document_refs
from ..assistant.session_documents import (
    attachment_extensions, extract_attachment, is_allowed_attachment,
)
from ..assistant.scope_offer import (
    format_scope_offer_prompt,
    decline_scope_offer as apply_scope_offer_decline,
)

# Labels for the candidate picker. Default is the original ambiguity-clarification
# flow; the "handoff" variant is reached from the in-chat scope prompt's
# "Choose another session" link (BU093).
# Markdown emphasis / heading / quote markers, dropped from search snippets.
_MARKDOWN_MARKS = re.compile(r"[*#`>]+")

_CANDIDATE_TITLE_DEFAULT = "SELECT A SESSION"
_CANDIDATE_BTN_DEFAULT = "Use Selected Session"
_CANDIDATE_TITLE_HANDOFF = "ASK IN SPECIFIC SESSION"
_CANDIDATE_BTN_HANDOFF = "Ask in Specific Session"

# BU118: the two mute toggles in the chat section's top-right corner. Each
# entry is (source, label, active icon, muted icon, fallback glyph).
_MUTE_TOGGLES = (
    ('mic', 'Microphone', 'icon_mic_on.svg', 'icon_mic_off.svg', '🎙'),
    ('system', 'System audio', 'icon_audio_on.svg', 'icon_audio_off.svg', '🔊'),
)
# BU119: the transcript source filter's stored values, in combo order.
TRANSCRIPT_FILTERS = ('all', 'mic', 'system')

_MUTE_BUTTON_SIZE = 34  # matches PixelToolButton(compact=True)
_MUTE_ROW_SPACING = 6
# Width of the toggle row, mirrored as a spacer on the other side of the search
# bar so the bar stays centred in the column.
_MUTE_ROW_WIDTH = len(_MUTE_TOGGLES) * _MUTE_BUTTON_SIZE + _MUTE_ROW_SPACING
from .screenshot_viewer import ScreenshotViewer
from .settings_dialog import (
    PixelToggle, SettingsDialog, TRANSCRIPTION_SERVICES, _SettingCard,
    apply_ai_preferences, on_battery,
)
from ..export import exporter
from .calendar_dialog import DueDateSender
from ..calendar_sync.due_dates import parse_due_date_entries
from .notepad import DEFAULT_HOTKEY, SessionGlobalHotkey, SessionNotepad
from .study_dialog import StudyDialog, add_study_settings  # BU199
from .companion import CompanionBridge, CompanionWindow  # BU223
from .companion.window import ON_TOP_PREF as COMPANION_ON_TOP_PREF  # BU223
from .companion.window import SESSION_START_WINDOW_PREF, STARTUP_WINDOW_PREF
from ..screenshots.hotkeys import ClipboardDeduper, is_reserved_by_windows, parse_hotkey

logger = logging.getLogger(__name__)
from .main_window.sidebar import SESSION_MIME, FOLDER_ICONS, FOLDER_KINDS, FOLDER_DEFAULT_COLOR, folder_label, folder_color_icon, session_in_folder, parse_tag_names, scope_folder_id, fill_folder_sidebar, SessionDragFilter, FolderSidebar, SessionSuggestionDelegate  # noqa: F401  (BU272)
from .main_window.recording import _CloudLiveEngine, _RecordingTranscriptionWorkers, _RecordingSessionManager  # noqa: F401  (BU272)
from .main_window.speaker_settings import SpeakerSettingsDialog  # noqa: F401  (BU272)
from .main_window.records import TranscriptRecord  # noqa: F401  (BU272)
from .main_window.threads import AssistantQueryThread, RagBackfillThread  # noqa: F401  (BU272)

# BU103: a live transcript bubble keeps growing through consecutive same-source
# chunks until either a real pause shows up or it's been running too long.
# A gap between one chunk's end and the next chunk's start bigger than ~1.5x
# the chunk duration means the VAD check upstream silently dropped a window -
# that dropped window *is* the pause (see docs/build_plan/BU103.md).
TRANSCRIPT_PAUSE_GAP_SECONDS = ChunkedAudioRecorder.CHUNK_DURATION * 1.5
TRANSCRIPT_MAX_GROUP_SECONDS = 60


def build_summary_section(title: str, body: str, link_for=None, kind=None):
    """One summary section and its due-date cards (BU133).

    A due-dates section with parsed entries gets a card per entry, each with
    its own Send to Calendar button; ``link_for(fingerprint)`` returns the
    stored calendar link for an entry, or None. Every other section keeps the
    rich-text body. Returns ``(section, cards)``.

    ``kind`` comes from the template's section (BU231), so a renamed Due Dates
    section still gets cards; without a kind, the title decides.
    """
    is_due = kind == "due_dates" if kind is not None else title == "Due Dates"
    entries = parse_due_date_entries(body) if is_due else []
    if not entries:
        return PixelCollapsibleSection(title, body), []
    cards = [
        PixelDueDateCard(entry, link_for(entry.fingerprint) if link_for else None)
        for entry in entries
    ]
    return PixelCollapsibleSection(title, body, body_widget=PixelDueDateList(cards)), cards


def regenerate_error_text(error) -> str:
    """One line for a failed Regenerate (BU234): what happened and what to do."""
    if isinstance(error, ValueError):
        return str(error)
    return (f"Could not make a new summary ({error}). The summary below is unchanged. "
            "Check Settings → AI and try again.")


def should_extend_group(group: Optional[dict], start_dt, end_dt) -> bool:
    """Whether a chunk starting at ``start_dt`` extends ``group``'s open bubble.

    The one grouping rule both transcript panels use (BU103, extracted in
    BU111): a chunk joins the source's currently open bubble while the pause
    before it stays under TRANSCRIPT_PAUSE_GAP_SECONDS and the bubble has not
    already been running for TRANSCRIPT_MAX_GROUP_SECONDS. Unknown timing
    (either datetime missing) always starts a new bubble, as before.
    """
    if group is None or start_dt is None or end_dt is None:
        return False
    last_end = group.get('last_end')
    group_start = group.get('start_dt')
    if last_end is None or group_start is None:
        return False
    gap = (start_dt - last_end).total_seconds()
    duration = (end_dt - group_start).total_seconds()
    return gap <= TRANSCRIPT_PAUSE_GAP_SECONDS and duration <= TRANSCRIPT_MAX_GROUP_SECONDS


def speaker_layout(rows) -> Optional[dict]:
    """``{'primary': n, 'speakers': [1, 2, ...]}`` for diarized transcript
    rows (BU168), the primary being the speaker with the most talk time;
    None for rows without speakers."""
    talk = {}
    names = {}
    for row in rows or ():
        speaker = row.get('speaker')
        if not speaker:
            continue
        if row.get('speaker_name'):
            names[speaker] = row['speaker_name']
        start, end = row.get('timestamp') or 0, row.get('end_timestamp') or 0
        talk[speaker] = talk.get(speaker, 0) + (end - start if end > start else len(row.get('text') or '') / 15)
    if not talk:
        return None
    layout = {'primary': max(sorted(talk), key=talk.get), 'speakers': sorted(talk)}
    if names:
        layout['names'] = names
    return layout


def bubble_look(source: str, speaker: Optional[int] = None, layout: Optional[dict] = None):
    """(label, align, variant, tag) of a transcript bubble. In a diarized
    session (``layout`` from :func:`speaker_layout`) the most-talk speaker sits
    on the right in blue, everyone else on the left in cream, each name tag in
    its own colour (BU168)."""
    if not speaker:
        mic = source == 'mic'
        return ("Mic" if mic else "System", "right" if mic else "left",
                "blue" if mic else "cream", None)
    primary = (layout or {}).get('primary') == speaker
    label = (layout or {}).get("names", {}).get(speaker, f"Speaker {speaker}")
    return (label, "right" if primary else "left", "blue" if primary else "cream",
            (label, theme.speaker_color(speaker, on_blue=primary)))


def resolve_chunk_selection(order, selected, anchor, clicked, modifiers,
                            extending: bool = False) -> tuple:
    """New (selection, anchor) after a click or drag onto chunk ``clicked``.

    Pure list math over ``order`` - the record indices of the chunks currently
    visible, in display order - so the gesture semantics are testable without a
    window. A *chunk* is the unit, not the bubble: a grouped bubble can hold a
    minute of speech, and the user asks about one thing inside it.

    - plain click replaces the selection with the clicked chunk;
    - ``extending`` (a sustained click dragged through the stream) selects the
      contiguous run from the anchor to wherever the cursor is now, so the
      selection follows the drag in both directions;
    - Ctrl+click toggles the clicked chunk and moves the anchor to it;
    - Ctrl+drag adds the dragged run to what was already selected;
    - Shift+click selects the run from the anchor, the same as a drag would.

    Chunks absent from ``order`` (hidden by a filter, or gone) drop out of the
    returned selection - which is what prunes a selection when a filter hides
    the bubble it was pointing at.
    """
    present = [i for i in order if i in set(selected)]
    if clicked not in order:
        return present, (anchor if anchor in order else None)

    ctrl = bool(modifiers & Qt.ControlModifier)
    shift = bool(modifiers & Qt.ShiftModifier)

    if (extending or shift) and anchor in order:
        lo, hi = sorted((order.index(anchor), order.index(clicked)))
        run = order[lo:hi + 1]
        if ctrl:
            # Ctrl+drag is additive: the run joins what was already held.
            keep = set(present) | set(run)
            return [i for i in order if i in keep], anchor
        return run, anchor

    if ctrl:
        if clicked in present:
            return [i for i in present if i != clicked], clicked
        keep = set(present) | {clicked}
        return [i for i in order if i in keep], clicked

    return [clicked], clicked


# -- folders and tags (BU190) ------------------------------------------------


from .workspace import WorkspaceNavigation, WorkspaceSidebar, semantic_icon
from .ui_kit.editorial import ResponsiveActionRow, editorial_action, editorial_font
from .workspace.docking import DockWorkspace
from .workspace.folder_scope import FolderScopeAssistant, choose_folders
from ..assistant.service import AnswerResponse
from ..search.folders import folder_names, folder_session_ids, keyword_rows


class PaneFocusController:
    """Pure focus-state core for the three top-level panes.

    Tracks which of ``("left", "center", "right")`` is the active pane. No Qt,
    no widget access - ``MainWindow`` owns one and translates the returned
    change-set into ``PixelPanel.set_active`` calls.
    """

    PANES = ("left", "center", "right")

    def __init__(self):
        self.active: Optional[str] = None

    def set_active(self, name: str) -> set:
        """Make ``name`` the active pane.

        Returns the set of pane names whose active-ness changed: ``{old, new}``
        on a real switch, ``{new}`` from empty, or an empty set when the name is
        invalid or already active.
        """
        if name not in self.PANES or name == self.active:
            return set()
        changed = {name}
        if self.active is not None:
            changed.add(self.active)
        self.active = name
        return changed


def resolve_pane_for_widget(widget, shells: dict) -> Optional[str]:
    """Walk ``widget``'s parent chain until it reaches one of ``shells``' values.

    ``shells`` maps pane name -> shell widget. Returns the matching pane name or
    ``None`` if the widget is unparented / outside all shells.
    """
    node = widget
    while node is not None:
        for name, shell in shells.items():
            if node is shell:
                return name
        node = node.parent()
    return None


class FindController:
    """Qt-free / DB-free match engine for the in-pane find bar (BU099).

    ``MainWindow`` injects three callables that surface the searchable corpus:
    ``search_conversations(terms) -> list[int]`` (left mode), and
    ``list_center_texts()`` / ``list_right_texts()`` returning the per-row text
    in display order (center / right modes). Matching rule, shared by every
    mode: a row matches when *every* term is a case-insensitive substring of it.
    """

    MODES = ("left", "center", "right")

    def __init__(self, search_conversations, list_center_texts, list_right_texts):
        self._search_conversations = search_conversations
        self._list_center_texts = list_center_texts
        self._list_right_texts = list_right_texts
        self.mode = "center"
        self.query = ""
        self.matches = []
        self.cursor = -1

    @staticmethod
    def parse_terms(query):
        return [t for t in (query or "").lower().split() if t]

    def _recompute(self):
        terms = self.parse_terms(self.query)
        if not terms:
            self.matches = []
        elif self.mode == "left":
            self.matches = list(self._search_conversations(terms))
        else:
            texts = (
                self._list_center_texts()
                if self.mode == "center"
                else self._list_right_texts()
            )
            self.matches = [
                i for i, text in enumerate(texts)
                if all(term in (text or "").lower() for term in terms)
            ]
        self.cursor = 0 if self.matches else -1

    def set_mode(self, mode):
        if mode in self.MODES:
            self.mode = mode
            self._recompute()

    def set_query(self, query):
        self.query = query
        self._recompute()

    def current(self):
        if 0 <= self.cursor < len(self.matches):
            return self.matches[self.cursor]
        return None

    def next(self):
        if not self.matches:
            return None
        self.cursor = (self.cursor + 1) % len(self.matches)
        return self.current()

    def prev(self):
        if not self.matches:
            return None
        self.cursor = (self.cursor - 1) % len(self.matches)
        return self.current()

    def match_label(self):
        if not self.matches:
            return (0, 0)
        return (self.cursor + 1, len(self.matches))


# BU272: the MainWindow mixins import helpers defined above, so they load here.
from .main_window.mute_mixin import MuteMixin  # noqa: F401  (BU272)
from .main_window.folders_mixin import FoldersMixin  # noqa: F401  (BU272)
from .main_window.notes_mixin import NotesMixin  # noqa: F401  (BU272)
from .main_window.summary_mixin import SummaryMixin  # noqa: F401  (BU272)
from .main_window.search_mixin import SearchMixin  # noqa: F401  (BU272)
from .main_window.transcript_mixin import TranscriptMixin  # noqa: F401  (BU272)
from .main_window.preferences_mixin import PreferencesMixin  # noqa: F401  (BU272)


class MainWindow(MuteMixin, FoldersMixin, NotesMixin, SummaryMixin, SearchMixin, TranscriptMixin, PreferencesMixin, WorkspaceNavigation, QMainWindow):
    """Main application window with session controls."""

    # Floor for the main window - small enough that the user can scale the
    # window freely, large enough that the collapsed-wing layout still fits.
    MAIN_MIN_SIZE = (760, 480)

    # Below this width the right transcripts wing is auto-collapsed even if
    # the window is technically maximized on a very small screen.
    RIGHT_WING_MIN_WINDOW_WIDTH = 1240

    # Text-scale presets for the summary window (BU100); index 1 is 100%.
    SUMMARY_SCALES = (0.85, 1.0, 1.2, 1.45, 1.75)

    # BU103: thread-safe hop for live transcription results (text, source,
    # timestamp_start, timestamp_end). A Qt signal - rather than
    # QMetaObject.invokeMethod/Q_ARG, which silently drops arguments beyond 3
    # in this PySide6 build - is used because Qt's own signal/slot argument
    # marshaling reliably carries all 4 strings across the audio thread ->
    # UI thread hop.
    _live_transcription_ready = Signal(str, str, str, str)

    # Perf rework: SessionManager now runs live transcription and
    # finalization (transcribe/index/summarize on Stop) on its own background
    # threads, so its status_callback / session_finalized_callback can fire
    # from a thread other than the UI's. These two signals are the only
    # thread-safe way in; _on_status_update / _on_session_finalized (the
    # callbacks SessionManager holds) do nothing but emit, and the real work
    # runs in the connected slot, on the UI thread, via QueuedConnection.

    _status_ready = Signal(str, bool)
    _session_finalized_ready = Signal(int, object)  # (session_id, outcome dict)
    # Diarization (BU165) reports from its own thread, through the same hop.
    _diarization_progress_ready = Signal(int, int, str)  # (session_id, percent, text)
    _diarization_finished_ready = Signal(int, bool, object)  # (session_id, ok, error)
    _speaker_layout = None  # see __init__

    # Generic version of the same hop, for a SessionManager.submit_job()
    # completion callback (Transcribe / Summarize / Upload Audio): carries a
    # zero-arg callable to run on the UI thread instead of a fixed payload.
    # See _post_to_ui().
    _ui_callback_ready = Signal(object)
    # A session's documents were added or removed (BU148); carries its id.
    documents_changed = Signal(int)

    def __init__(self):
        super().__init__()
        if self._get_preference("interface_language", "en") == "es":
            app = QApplication.instance()
            if getattr(app, "_chronicle_translator", None) is None:
                translator = QTranslator(app)
                if translator.load(str(paths.asset_path("translations", "chronicle_es.qm"))):
                    app.installTranslator(translator)
                    app._chronicle_translator = translator
        self.setWindowTitle('Chronicle')
        # Builds its own title bar (_create_central_widget). Must be flagged
        # before the window is shown, or the app-wide
        # PixelWindowChrome pins a second bar over it at (0, 0) - off-screen
        # by the snap overhang once maximized.
        self.setProperty('pixelChrome', False)
        # The window is free to be dragged to any scale: the floor is only
        # what the smallest column combination physically needs. Below full
        # size the right transcripts wing auto-collapses (see
        # _sync_right_wing), which is what keeps the centre workspace usable
        # at small widths.
        self.setMinimumSize(*self.MAIN_MIN_SIZE)
        # Opens maximized; this is the size un-maximizing goes back to, so it
        # must fit the screen: ~80% of the work area, centred.
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = max(self.MAIN_MIN_SIZE[0], min(1400, int(avail.width() * 0.8)))
            h = max(self.MAIN_MIN_SIZE[1], min(900, int(avail.height() * 0.8)))
            self.setGeometry(avail.x() + (avail.width() - w) // 2,
                             avail.y() + (avail.height() - h) // 2, w, h)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)

        
        sessions_path = str(paths.sessions_dir())
        
        # Session manager
        self.session_manager: TemplateSessionManager = None
        
        # UI state
        self._is_recording = False
        
        # Detached assistant window
        self._detached_assistant_window = None
        
        # VAD settings
        self._vad_threshold = 30  # Default 30%
        self._vad_aggressiveness = 2  # Default mode 2
        
        # Flag to track if we're viewing historical transcripts (not live)
        self._viewing_historical_transcripts = False
        # BU138: the displayed session is an inserted (text-file) transcript.
        self._displaying_inserted_transcript = False

        # Transcription view components (for chat-like display)
        self._transcription_scroll_area = None
        self._transcription_container = None
        self._transcription_layout = None
        # BU111: structured chunks, not display strings. _transcription_history
        # stays available as a read-only property of display_text values for
        # the BU101 download and any other string consumer.
        self._transcript_records: list[TranscriptRecord] = []
        self._transcription_filter = 'all'  # Filter state: 'all', 'mic', or 'system'
        self._transcription_autoscroll = True  # Stick to bottom while the user hasn't scrolled up
        # BU103: one "open group" per source ('mic' / 'system') the live stream
        # is currently appending to - {row, bubble, start_dt, last_end_dt}.
        self._transcript_groups = {}
        self._live_transcription_ready.connect(
            self._append_transcription, Qt.QueuedConnection
        )
        self._status_ready.connect(self._apply_status_update, Qt.QueuedConnection)
        self._session_finalized_ready.connect(
            self._apply_session_finalized, Qt.QueuedConnection
        )
        self._diarization_progress_ready.connect(
            self._apply_diarization_progress, Qt.QueuedConnection)
        self._diarization_finished_ready.connect(
            self._apply_diarization_finished, Qt.QueuedConnection)
        # session_id -> (percent, stage text) while a diarization runs (BU167);
        # on the window, not the All Sessions dialog, so reopening it keeps the bar.
        self._diarization_progress = {}
        # The displayed session's speakers (BU168): {'primary': n, 'speakers': [...]}.
        self._speaker_layout = None
        self.documents_changed.connect(self._update_documents_chip)
        self._ui_callback_ready.connect(self._run_ui_callback, Qt.QueuedConnection)

        # Assistant panel state
        self._current_question = None  # Store original question for retry
        self._current_candidates = []  # Store current candidates for selection
        self._candidate_list_widget = None  # List widget for candidate selection
        self._current_conversation_id = None  # Store conversation ID for follow-up questions
        self._screenshot_refs_shown = False  # "View screenshot" buttons appear once per chat
        self._thinking_message_widget = None  # Track "Thinking..." message for replacement
        self._assistant_thread = None  # Track active assistant query thread
        self._pending_scope_prompt = None  # Live BU093 in-chat scope offer (main view)
        self._pending_detached_scope_prompt = None  # (frame, yes_btn, no_btn) in detached view
        
        # Session search components
        self._recent_sessions = []  # Store sessions for dropdown

        # Perf rework: sessions currently finalizing (transcribe/index/
        # summarize) on SessionManager's background job thread, and the
        # currently-open All Sessions dialog if any (kept in sync when a
        # background finalize completes while it's open).
        self._finalizing_session_ids = set()
        self._all_sessions_dialog = None

        # BU110: open screenshot viewers (session_id -> viewer; non-modal, one
        # per session), the system-wide capture hotkey held while a session
        # is live, and the opt-in clipboard import of Win+Shift+S snips.
        self._screenshot_viewers = {}
        self._summary_windows = {}  # session_id -> open (non-modal) summary window
        self._viewers_hidden_for_capture = []
        self._capture_in_progress = False
        self._capture_hotkey = SessionGlobalHotkey(lambda: int(self.winId()), parent=self)
        self._capture_hotkey.activated.connect(self._on_capture_hotkey)
        self._capture_hotkey_fallback = None
        self._capture_hotkey_failed_spec = None
        self._notepad = None
        self._notes_dialog = None
        self._notes_tabs = None
        self._notes_global_hotkey = SessionGlobalHotkey(
            lambda: int(self.winId()), hotkey_id=0xB191, parent=self)
        self._notes_global_hotkey.activated.connect(self._focus_live_notes)
        self._notes_shortcut = QShortcut(self)
        self._notes_shortcut.setContext(Qt.ApplicationShortcut)
        self._notes_shortcut.activated.connect(self._focus_live_notes)
        self._notes_shortcut.setEnabled(False)
        self._notes_hotkey_state = None
        self._clipboard_deduper = ClipboardDeduper()
        if SCREENSHOT.get("import_clipboard_snips"):
            QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)

        # Right transcripts wing: hidden automatically whenever the window is
        # not at full size, restored when it is. _right_wing_user_hidden is the
        # separate, explicit reason to keep it hidden (the transcripts are
        # detached into their own window), which auto-restore must not undo.
        self._right_wing_user_hidden = False

        # Sidebar collapse state. The collapsed rail keeps action/session icons visible
        # and gives the reclaimed horizontal space only to the answers viewport.
        self._sidebar_collapsed = False
        self._sidebar_expanded_min_width = 250
        self._sidebar_expanded_max_width = 278
        self._sidebar_collapsed_width = 86 if theme.is_pixel() else 64
        # Square icon buttons on the sidebar rail (BU157: smaller ghost
        # circles in Boring Corporate).
        self._rail_button_size = 54 if theme.is_pixel() else 40
        self._center_control_max_width = 1620 if theme.is_pixel() else 600
        self._search_bar_max_width = 750  # Session scope/search bar at the top
        
        # Create UI components
        self._create_settings_actions()
        settings = self._load_preferences()
        self._create_central_widget()
        self._create_status_bar()
        self._sync_right_wing()
        
        # Initialize session manager
        self._init_session_manager(sessions_path)
        self._restore_vad_settings(settings)
        self._init_companion()  # BU223

    def eventFilter(self, obj, event):
        if (event.type() in (event.Type.ChildAdded, event.Type.ChildRemoved,
                             event.Type.LayoutRequest)
                and obj is getattr(self, '_answer_container', None)):
            # Deferred: ChildAdded arrives in the middle of the row's
            # reparenting, and showing the answers area then leaves the new
            # row hidden (the first message never appeared). BU157
            QTimer.singleShot(0, self._sync_empty_chat_state)

        if obj is getattr(self, 'session_search_input', None):
            if event.type() == QEvent.MouseButtonPress or (
                event.type() == QEvent.FocusIn
                and event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)
            ):
                if getattr(self, '_search_input_shows_session', False):
                    self.session_search_input.clear()
                    self._on_workspace_session_query_edited("")
                else:
                    self._show_session_suggestions(self.session_search_input.text())
            elif event.type() == QEvent.KeyPress:
                popup = self._session_completer.popup()
                key = event.key()
                if popup.isVisible() and key in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
                    index = popup.currentIndex()
                    if key != Qt.Key_Escape and index.isValid():
                        self._on_session_completer_selected(index.data(Qt.UserRole))
                    popup.hide()
                    return True
                if key in (Qt.Key_Down, Qt.Key_Up) and not popup.isVisible():
                    if not getattr(self, '_search_input_shows_session', False):
                        self._show_session_suggestions(self.session_search_input.text())
                        return popup.isVisible()
        return super().eventFilter(obj, event)

    @property
    def _transcription_history(self) -> list:
        """Display strings for the chunks currently on screen (BU111 shim).

        Read-only: the records in ``_transcript_records`` are the source of
        truth. Kept so the BU101 transcript download keeps writing exactly the
        lines it wrote before the records landed.
        """
        return [r.display_text for r in self._transcript_records]
    
    def keyPressEvent(self, event):
        """Handle key press events."""
        if event.key() == Qt.Key_Escape:
            # A visible find bar consumes Esc first (BU099).
            if getattr(self, "_find_bar", None) and self._find_bar.isVisible():
                self._close_find_bar()
                return
            # Esc returns to a clean Chat home, as on launch: no scope, no chat.
            self._clear_scope()
            self._on_new_chat_clicked()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._pad_snap_overhang()
        self._sync_right_wing()
        if getattr(self, "_find_bar", None) and self._find_bar.isVisible():
            self._position_find_bar()

    def moveEvent(self, event):
        super().moveEvent(event)
        # Maximizing resizes before it moves: the overhang is only right
        # once both have landed.
        self._pad_snap_overhang()

    def _pad_snap_overhang(self):
        """Maximized, the snap-enabled frame overhangs the screen edges;
        push the content back inside the visible work area."""
        layout = getattr(self, '_backdrop_layout', None)
        if layout is None:
            return
        o = snap_overhang(self)
        grip = PixelResizeFrame.GRIP
        layout.setContentsMargins(grip + o.left(), o.top(), grip + o.right(), grip + o.bottom())

    def showEvent(self, event):
        super().showEvent(event)
        # Aero Snap for the frameless window; re-applied on every show since
        # re-flagging the window recreates its native handle.
        enable_native_snap(self)

    def changeEvent(self, event):
        # Maximize / restore arrives as a window-state change, not always as a
        # resize, so the wing has to be re-evaluated here too.
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self._sync_right_wing()
            if getattr(self, "title_bar", None):
                self.title_bar.sync_state()

    def _is_full_size(self) -> bool:
        """True when the window is maximized or full screen and wide enough
        to actually hold the three-column layout."""
        if not (self.isMaximized() or self.isFullScreen()):
            return False
        return self.width() >= self.RIGHT_WING_MIN_WINDOW_WIDTH

    def _sync_right_wing(self):
        """Show the right transcripts wing only at full size.

        Anything smaller gives its width back to the centre workspace, which
        is the column that has to stay usable while the window is scaled down.
        A wing hidden for an explicit reason stays hidden whatever the window
        size.
        """
        if hasattr(self, 'dock_workspace'):
            return
        right_shell = getattr(self, 'right_shell', None)
        if right_shell is None:
            return
        should_show = (getattr(self, "_workspace_name", "chat") == "chat"
                       and self._is_full_size()
                       and not getattr(self, '_right_wing_user_hidden', False))
        if right_shell.isVisible() != should_show:
            right_shell.setVisible(should_show)
    
    def _clear_scope(self):
        """Clear the current scope and reset to default state."""
        self._selected_session_id = None
        self._clearing_scope = True
        try:
            self.scope_combo.setCurrentIndex(self.scope_combo.findData("any"))
            self.session_search_input.clear()
            self._search_input_shows_session = False
            self._clear_transcription_view()
        finally:
            self._clearing_scope = False
        self._update_scope_label()

        logger.info("Scope cleared via ESC key")

    def _init_session_manager(self, sessions_path: str):
        """Initialize the session manager.
        
        Args:
            sessions_path: Path to sessions directory
        """
        try:
            self.session_manager = _RecordingSessionManager(
                read_preferences=self._read_preferences,
                base_path=sessions_path,
                db_path=str(paths.db_path()),
                status_callback=self._on_status_update,
                live_transcription_ui_callback=self._on_live_transcription,
                session_finalized_callback=self._on_session_finalized,
                diarization_progress_callback=self._diarization_progress_ready.emit,
                diarization_finished_callback=self._diarization_finished_ready.emit,
                audio_removed_callback=lambda: self._post_to_ui(self._refresh_audio_retention_cards),
            )
            self.session_manager.check_compact_model()  # BU182: first-run accuracy check

            # Initialize Assistant Answer Service
            self.assistant_service = FolderScopeAssistant(
                db=self.session_manager.db, follow_session_language=True
            )
            self._register_answer_modes()

            self._notepad = SessionNotepad(self.session_manager.db, self)
            self._notepad.screenshot_saved.connect(self._on_note_screenshot_saved)
            self._notepad.font_size_requested.connect(
                lambda size: self._set_notepad_preference("notepad_font_size", size))
            self._apply_notepad_preferences()

            # Track active/selected session for assistant
            self._active_session_id = None
            self._selected_session_id = None
            self._search_input_shows_session = False

            # BU119: the session/scope the user left behind is restored. The
            # chat deliberately is not - _load_past_conversations only lists
            # past conversations, and a launch always starts a new one.
            self._update_ui_state()
            self._load_past_conversations()
            self._refresh_session_completer()
            self._restore_session_scope()
            self._on_status_update('App Started')

            # Mic and system audio always start on; the last run's mute
            # choice is not remembered.
            self._restore_muted_sources()

            # Finish any session the last run left mid-way (closed or
            # crashed while active/paused/processing, or stopped without
            # finalizing) - runs in the background, one at a time.
            try:
                pending = self.session_manager.finalize_pending_sessions()
                if pending:
                    self._finalizing_session_ids.update(pending)
                    self._on_status_update(
                        f"Finishing {len(pending)} session(s) left over from last time…"
                    )
            except Exception as e:
                logger.error(f"Failed to queue pending session finalization: {e}")
        except Exception as e:
            self._on_status_update(f'Failed to initialize: {str(e)}', is_error=True)
            QMessageBox.critical(self, 'Error', f'Failed to initialize: {str(e)}')
    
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
            self._answer_layout.setContentsMargins(42, 18, 42, 18)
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

        reply = QMessageBox.question(
            self,
            'Delete Conversation',
            "Permanently delete this conversation? This removes it and all its "
            "messages from the database and cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply != QMessageBox.Yes:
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
    


    @staticmethod
    def _present_window(window: QDialog):
        """Show a summary / screenshot window in front of everything else.

        These windows are non-modal, so several can stay open side by side
        and none blocks another. The exception is when a modal dialog (All
        Sessions) is up: a non-modal window would open behind it and ignore
        input, so it becomes modal too and stacks on top until closed.
        """
        if not window.isVisible() and QApplication.activeModalWidget() is not None:
            window.setWindowModality(Qt.ApplicationModal)
        if window.isMinimized():
            window.showNormal()
        window.show()
        window.raise_()
        window.activateWindow()


    def _on_show_app_logs_toggled(self, checked):
        """Show or hide the app log line and remember the choice."""
        self._apply_app_logs_visibility(checked)
        self._update_preferences({'show_app_logs': bool(checked)})

    def _apply_app_logs_visibility(self, visible: bool):
        if hasattr(self, 'app_logs_container'):
            self.app_logs_container.setVisible(visible)


    # --- BU119: state that used to be forgotten at every launch -------------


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


    def _make_icon(self, filename: str) -> QIcon:
        """Load a pixel SVG icon from src/assets/pixel."""
        try:
            if not theme.is_pixel():
                icon = semantic_icon(filename)
                if icon is not None:
                    return icon
            return QIcon(asset_path(filename))
        except Exception:
            return QIcon()

    def _create_icon_tool_button(self, icon_filename: str, fallback_text: str, tooltip: str, callback) -> QToolButton:
        """Create a square pixel icon tool button with SVG fallback text."""
        button = PixelToolButton()
        button.setToolTip(tooltip)
        button.setIcon(self._make_icon(icon_filename))
        button.setText(fallback_text)
        size = 28 if theme.is_pixel() else 16
        button.setIconSize(QSize(size, size))
        button.setAccessibleName(tooltip)
        button.setMinimumSize(self._rail_button_size, self._rail_button_size)
        button.clicked.connect(callback)
        return button


    def _create_central_widget(self):
        """Create the pixel-art three-column Chronicle workspace."""
        self.setStyleSheet(app_qss())

        # Frameless window: a pixel-art title bar replaces the Windows chrome,
        # and the backdrop's outer margin is the resize grip.
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        # Has its own title bar; the app-wide PixelWindowChrome skips it.
        self.setProperty('pixelChrome', False)
        backdrop = PixelResizeFrame(self)
        # Explicit blue backdrop behind the three panels (was reading as black).
        backdrop.setObjectName("CentralBackdrop")
        backdrop.setAttribute(Qt.WA_StyledBackground, True)
        backdrop.setStyleSheet("QWidget#CentralBackdrop { background: #0E2A6B; }")
        self.setCentralWidget(backdrop)
        grip = PixelResizeFrame.GRIP
        backdrop_layout = QVBoxLayout(backdrop)
        backdrop_layout.setContentsMargins(grip, 0, grip, grip)
        backdrop_layout.setSpacing(0)
        self._backdrop_layout = backdrop_layout
        self.title_bar = PixelTitleBar(self, 'Chronicle')
        # The sidebar already shows the name; the bar only carries the buttons.
        self.title_bar.title_label.hide()
        backdrop_layout.addWidget(self.title_bar, 0)

        central_widget = QWidget()
        backdrop_layout.addWidget(central_widget, 1)
        central_layout = QHBoxLayout(central_widget)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(8)
        self.central_layout = central_layout

        self.left_shell = self._build_left_sidebar()
        self.center_shell = self._build_center_workspace()
        self.right_shell = self._build_transcripts_panel()

        # Three zones:
        # - left_shell is collapsible
        # - right_shell remains fixed
        # - center_shell is the only column with horizontal stretch
        # Inside center_shell, only the answers viewport consumes the extra width.
        central_layout.addWidget(self.left_shell, 0)
        if not theme.is_pixel():
            # Boring Corporate (BU157): the columns sit flush on one black
            # canvas, separated by hairlines instead of floating boxes.
            central_layout.setSpacing(0)
            self._sidebar_divider = self._make_column_divider()
            central_layout.addWidget(self._sidebar_divider, 0)
        self.workspace_stack = QStackedWidget()
        self.dock_workspace = DockWorkspace(self.center_shell, self.right_shell)
        workspace_page = QFrame()
        workspace_page.setObjectName("TealWorkspace")
        workspace_layout = QVBoxLayout(workspace_page)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)
        if not theme.is_pixel():
            workspace_page.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#TealWorkspace {{ background: {theme.semantic('canvas')};
                    border: 1px solid {theme.semantic('workspace_edge')}; border-radius: 20px; }}
            """)
            workspace_layout.setContentsMargins(10, 10, 10, 10)
            workspace_layout.setSpacing(8)
            self._sidebar_divider.hide()
        workspace_layout.addWidget(self.workspace_header)
        self._init_chat_agenda(self._chat_agenda_layout, workspace_layout)
        self._init_meeting_detector(workspace_layout)
        workspace_layout.addWidget(self.dock_workspace, 1)
        self.workspace_stack.addWidget(workspace_page)
        self.workspace_stack.addWidget(self._build_sessions_workspace())
        self._workspace_name = "chat"
        central_layout.addWidget(self.workspace_stack, 1)

        self._wire_pane_focus()
        self._wire_find_bar()

    @staticmethod
    def _make_column_divider() -> QWidget:
        """A 1px vertical hairline between two flush columns (BU157)."""
        divider = QWidget()
        divider.setFixedWidth(1)
        divider.setAttribute(Qt.WA_StyledBackground, True)
        divider.setStyleSheet(theme.NATIVE_QSS + "QWidget { background: #262626; }")
        return divider

    # =========================
    # Active pane focus model (BU098)
    # =========================

    def _wire_pane_focus(self):
        """Set up the mutually-exclusive active-pane substrate over the three
        top-level shells. Background clicks and keyboard focus both drive it.
        """
        self._panes = {
            "left": self.left_shell,
            "center": self.center_shell,
            "right": self.right_shell,
        }
        self._pane_focus = PaneFocusController()

        for name, shell in self._panes.items():
            shell.clicked.connect(lambda n=name: self._set_active_pane(n))

        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_global_focus_changed)

        self._set_active_pane("center")

    @property
    def _active_pane(self) -> Optional[str]:
        return self._pane_focus.active

    def _set_active_pane(self, name: str):
        changed = self._pane_focus.set_active(name)
        for p in changed:
            self._panes[p].set_active(self._pane_focus.active == p)
        # A find bar left open over another pane loses its relevance.
        if changed and getattr(self, "_find_bar", None) and self._find_bar.isVisible():
            if self._pane_focus.active != getattr(self, "_find_bar_pane", None):
                self._close_find_bar()

    def _on_global_focus_changed(self, old, now):
        if now is None:
            return
        pane = resolve_pane_for_widget(now, self._panes)
        if pane is not None:
            self._set_active_pane(pane)

    # =========================
    # In-pane find bar (BU099)
    # =========================


    # --- corpus adapters (the only DB / widget access) ------------------

    def _layout_rows(self, layout):
        return [
            layout.itemAt(i).widget()
            for i in range(layout.count())
            if layout.itemAt(i).widget() is not None
        ]


    # --- open / close / position -------------------------------------


    # --- match application ------------------------------------------


    def _build_left_sidebar(self) -> QWidget:
        """Build the left Chronicle sidebar: brand, actions, history, controls."""
        panel = WorkspaceSidebar()
        panel.setMinimumWidth(self._sidebar_expanded_min_width)
        panel.setMaximumWidth(self._sidebar_expanded_max_width)
        # Same type as the session cards in the All Sessions window:
        # Courier New, bold, 11pt, cream.
        panel.setStyleSheet(
            "QListWidget, QPushButton, QToolButton { font-family: 'Courier New';"
            " font-size: 11pt; font-weight: 700; color: #FFF0BF; }"
        )
        corporate = not theme.is_pixel()
        if corporate:
            panel.setStyleSheet(theme.NATIVE_QSS + (
                "QWidget { background: transparent; }"
                f"QListWidget {{ font-size: 16px; font-weight: 400; color: {theme.semantic('text')}; }}"))
        layout = QVBoxLayout(panel)
        margins = (20, 8, 10, 10) if corporate else (10, 10, 10, 10)
        layout.setContentsMargins(*margins)
        layout.setSpacing(5 if corporate else 10)
        self._sidebar_layout = layout
        nav_icon = QSize(20, 20) if corporate else QSize(28, 28)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.sidebar_brand = QLabel("Chronicle")
        self.sidebar_brand.setObjectName("BrandTitle")
        if corporate:
            self.sidebar_brand.setStyleSheet("QLabel#BrandTitle { font-weight: 400; }")
            editorial_font(self.sidebar_brand, 2.2)
            self.sidebar_brand.setStyleSheet(self.sidebar_brand.styleSheet() +
                "QLabel#BrandTitle { font-size: 27px; font-weight: 700; }")
        header.addWidget(self.sidebar_brand, 1)

        self.sidebar_menu_button = PixelToolButton()
        self.sidebar_menu_button.setIcon(self._make_icon("icon_menu.svg"))
        self.sidebar_menu_button.setIconSize(QSize(30, 30))
        self.sidebar_menu_button.setText("☰")
        self.sidebar_menu_button.setToolTip("Collapse sidebar")
        self.sidebar_menu_button.setMinimumSize(50, 50)
        if corporate:
            self.sidebar_menu_button.setText("")
            self.sidebar_menu_button.setIconSize(nav_icon)
            self.sidebar_menu_button.setFixedSize(36, 36)
        self.sidebar_menu_button.clicked.connect(self._toggle_left_sidebar)
        set_accent(self.sidebar_menu_button, "menu")
        header.addWidget(self.sidebar_menu_button, 0)
        self.sidebar_header_layout = header
        layout.addLayout(header)
        if corporate:
            layout.addSpacing(14)

        track = QFrame()
        track.setObjectName("WorkspaceSwitch")
        track.setStyleSheet(f"QFrame#WorkspaceSwitch {{ background: {theme.semantic('hover')}; border-radius: 15px; }}")
        switch = QHBoxLayout(track)
        switch.setContentsMargins(3, 3, 3, 3)
        switch.setSpacing(2)
        self.chat_workspace_button = QPushButton("Chat")
        self.sessions_workspace_button = QPushButton("Sessions")
        for button, name in ((self.chat_workspace_button, "chat"),
                             (self.sessions_workspace_button, "sessions")):
            button.setCheckable(True)
            editorial_action(button, name, segment=True, size=18 if corporate else 14)
            if corporate:
                button.setStyleSheet(button.styleSheet() + "QPushButton { font-size: 16px; }")
            if corporate and name == "chat":
                button.setStyleSheet(button.styleSheet() + f"""
                    QPushButton:checked {{ background: {theme.semantic('workspace_chat_strip')};
                        color: {theme.semantic('workspace_accent')}; }}
                """)
            button.setAccessibleName(name.title() + " workspace")
            button.clicked.connect(lambda checked=False, n=name: self._show_workspace(n))
            switch.addWidget(button)
        self.chat_workspace_button.setChecked(True)
        layout.addWidget(track)
        self.recording_indicator = QLabel("")
        self.recording_indicator.hide()
        self.recording_indicator.setWordWrap(True)
        if corporate:
            self.recording_indicator.setStyleSheet("font-size: 15px;")
        self.recording_indicator.setAccessibleName("Recording status")
        layout.addWidget(self.recording_indicator)
        if corporate:
            layout.addSpacing(12)
        self._recording_status_timer = QTimer(self)
        self._recording_status_timer.timeout.connect(self._refresh_recording_indicator)
        self._recording_status_timer.start(1000)

        self.new_chat_button = PixelButton("  New Chat", sidebar=True)
        self.new_chat_button.setIcon(self._make_icon(
            "icon_grid_light.svg" if theme.is_classic() else "icon_grid.svg"))
        set_accent(self.new_chat_button, "primary")
        self.new_chat_button.setIconSize(nav_icon)
        self.new_chat_button.clicked.connect(self._on_new_chat_clicked)
        layout.addWidget(self.new_chat_button)

        self.search_chats_button = PixelButton("  Search Chats", sidebar=True)
        self.search_chats_button.setIcon(self._make_icon(
            "icon_search_light.svg" if theme.is_classic() else "icon_search_synth.svg"))
        self.search_chats_button.setIconSize(nav_icon)
        self.search_chats_button.clicked.connect(self._open_search_dialog)
        layout.addWidget(self.search_chats_button)

        self.settings_button = PixelButton("  Settings", sidebar=True)
        self.settings_button.setIcon(self._make_icon(
            "icon_settings.svg" if theme.is_classic() else "icon_settings_synth.svg"))
        self.settings_button.setIconSize(nav_icon)
        self.settings_button.clicked.connect(self._open_settings_dialog)
        layout.addWidget(self.settings_button)

        self._sidebar_action_buttons = [
            (self.new_chat_button, "  New Chat", "New chat"),
            (self.search_chats_button, "  Search Chats", "Search chats"),
            (self.settings_button, "  Settings", "Settings"),
        ]

        if corporate:
            for button, _, _ in self._sidebar_action_buttons:
                button.setStyleSheet(button.styleSheet() + "QPushButton#PixelButton { font-size: 16px; }")
                button.setMinimumHeight(42)

        self.sidebar_history_panel = PixelPanel(inner=True)
        history_panel = self.sidebar_history_panel
        history_layout = QVBoxLayout(history_panel)
        history_layout.setContentsMargins(8, 8, 8, 8)
        history_layout.setSpacing(6)
        if corporate:
            # Flush on the sidebar under a small grey "Chats" label.
            history_panel.set_flat(True)
            history_layout.setContentsMargins(0, 18, 0, 0)
            history_layout.setSpacing(2)
            layout.addSpacing(6)
        history_label = QLabel("Conversations")
        history_label.setStyleSheet(f"font-size: {15 if corporate else 12}px; font-weight: 600;")
        history_layout.addWidget(history_label)

        self.conversations_list = QListWidget()
        self.conversations_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.conversations_list.setSpacing(4)
        self.conversations_list.setItemDelegate(
            PixelConversationDelegate(self.conversations_list)
        )
        self.conversations_list.setUniformItemSizes(True)
        self.conversations_list.itemClicked.connect(self._on_conversation_selected)
        self.conversations_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.conversations_list.customContextMenuRequested.connect(
            self._show_conversation_context_menu
        )
        history_layout.addWidget(self.conversations_list, 1)
        layout.addWidget(history_panel, 1)

        self.sidebar_collapse_spacer = QWidget()
        self.sidebar_collapse_spacer.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Expanding)
        self.sidebar_collapse_spacer.setVisible(False)
        layout.addWidget(self.sidebar_collapse_spacer, 1)

        if corporate:
            # Session controls sit under a hairline, like a chat app's
            # account area at the foot of the sidebar.
            rule = QWidget()
            rule.setFixedHeight(1)
            rule.setAttribute(Qt.WA_StyledBackground, True)
            rule.setStyleSheet(theme.NATIVE_QSS + "QWidget { background: #262626; }")
            layout.addSpacing(6)
            layout.addWidget(rule)
            layout.addSpacing(4)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 4, 0, 0)
        controls.setSpacing(8)
        self.sidebar_controls_layout = controls

        self.play_stop_button = self._create_icon_tool_button("icon_play.svg", "▶", interface_text("Start Session"), self._on_play_stop_clicked)
        controls.addWidget(self.play_stop_button)

        self.stop_visual_button = self._create_icon_tool_button("icon_stop.svg", "■", "Stop Session", self._on_stop_session)
        controls.addWidget(self.stop_visual_button)

        self.screenshot_icon_button = self._create_icon_tool_button("icon_camera.svg", "▣", "Take Screenshot", self._on_take_screenshot)
        controls.addWidget(self.screenshot_icon_button)

        self.view_summary_icon_button = self._create_icon_tool_button("icon_summary.svg", "▤", "View Summary", self._on_view_summary_icon_clicked)
        controls.addWidget(self.view_summary_icon_button)

        self.view_screenshots_icon_button = self._create_icon_tool_button("icon_export.svg", "□", "View Screenshots", self._on_view_screenshots_icon_clicked)
        self.view_screenshots_icon_button.setVisible(False)
        controls.addWidget(self.view_screenshots_icon_button)

        self._cloud_transcription_icon = QLabel("☁")
        self._cloud_transcription_icon.setAlignment(Qt.AlignCenter)
        self._cloud_transcription_icon.hide()
        controls.addWidget(self._cloud_transcription_icon)

        self._sidebar_session_control_buttons = [
            self.play_stop_button,
            self.stop_visual_button,
            self.screenshot_icon_button,
            self.view_summary_icon_button,
            self.view_screenshots_icon_button,
        ]

        if corporate:
            for button in self._sidebar_session_control_buttons:
                button.setIconSize(nav_icon)
        layout.addLayout(controls)
        return panel

    def _set_style_property(self, widget: QWidget, name: str, value):
        """Set a dynamic Qt style property and force QSS to re-evaluate it."""
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    def _toggle_left_sidebar(self):
        """Collapse/expand the left navigation panel."""
        self._set_left_sidebar_collapsed(not self._sidebar_collapsed)

    def _set_left_sidebar_collapsed(self, collapsed: bool):
        """
        Collapsed layout contract:
        - the left rail becomes icon-only;
        - New Chat, Search Chats and Settings remain visible as icons;
        - session controls remain visible as icon buttons at the bottom;
        - history/brand text disappear;
        - the right transcript panel and center control bars keep their dimensions;
        - only the answer scroll viewport receives the reclaimed horizontal space.
        """
        self._sidebar_collapsed = collapsed

        self.chat_workspace_button.setText("C" if collapsed else "Chat")
        self.sessions_workspace_button.setText("S" if collapsed else "Sessions")
        self.recording_indicator.setVisible(bool(self.recording_indicator.text()))
        if collapsed:
            self.left_shell.setMinimumWidth(self._sidebar_collapsed_width)
            self.left_shell.setMaximumWidth(self._sidebar_collapsed_width)
            self.sidebar_brand.setVisible(False)
            self.sidebar_history_panel.setVisible(False)
            self.sidebar_collapse_spacer.setVisible(True)

            rail = self._rail_button_size
            self.sidebar_menu_button.setText("›" if theme.is_pixel() else "")
            self.sidebar_menu_button.setToolTip("Expand sidebar")
            self.sidebar_menu_button.setMinimumSize(rail, rail)
            self.sidebar_menu_button.setMaximumSize(rail, rail)

            for button, _expanded_text, tooltip in self._sidebar_action_buttons:
                button.setText("")
                button.setToolTip(tooltip)
                self._set_style_property(button, "iconOnly", True)
                button.setMinimumSize(rail, rail)
                button.setMaximumSize(rail, rail)
                self._sidebar_layout.setAlignment(button, Qt.AlignHCenter)
            self.sidebar_header_layout.setAlignment(self.sidebar_menu_button, Qt.AlignHCenter)

            self.sidebar_controls_layout.setDirection(QBoxLayout.TopToBottom)
            self.sidebar_controls_layout.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            self.sidebar_controls_layout.setSpacing(8)
            for button in self._sidebar_session_control_buttons:
                button.setMinimumSize(rail, rail)
                button.setMaximumSize(rail, rail)
                self.sidebar_controls_layout.setAlignment(button, Qt.AlignHCenter)

            self._answer_layout.setContentsMargins(32, 18, 32, 18)
        else:
            self.left_shell.setMinimumWidth(self._sidebar_expanded_min_width)
            self.left_shell.setMaximumWidth(self._sidebar_expanded_max_width)
            self.sidebar_brand.setVisible(True)
            self.sidebar_history_panel.setVisible(True)
            self.sidebar_collapse_spacer.setVisible(False)

            self.sidebar_menu_button.setToolTip("Collapse sidebar")
            if theme.is_pixel():
                self.sidebar_menu_button.setText("☰")
                self.sidebar_menu_button.setMinimumSize(50, 50)
                self.sidebar_menu_button.setMaximumSize(16777215, 16777215)
            else:
                self.sidebar_menu_button.setFixedSize(36, 36)

            for button, expanded_text, tooltip in self._sidebar_action_buttons:
                button.setText(expanded_text)
                button.setToolTip(tooltip)
                self._set_style_property(button, "iconOnly", False)
                button.setMinimumHeight(52 if theme.is_pixel() else 42)
                button.setMaximumSize(16777215, 16777215)
                self._sidebar_layout.setAlignment(button, Qt.Alignment())
            self.sidebar_header_layout.setAlignment(self.sidebar_menu_button, Qt.Alignment())

            self.sidebar_controls_layout.setDirection(QBoxLayout.LeftToRight)
            self.sidebar_controls_layout.setAlignment(Qt.AlignLeft | Qt.AlignBottom)
            self.sidebar_controls_layout.setSpacing(8)
            for button in self._sidebar_session_control_buttons:
                button.setMinimumSize(self._rail_button_size, self._rail_button_size)
                button.setMaximumSize(16777215, 16777215)
                if not theme.is_pixel():
                    button.setMaximumSize(self._rail_button_size, self._rail_button_size)
                self.sidebar_controls_layout.setAlignment(button, Qt.Alignment())

            self._answer_layout.setContentsMargins(42, 18, 42, 18)

        self.left_shell.updateGeometry()
        self.center_shell.updateGeometry()
        self._answer_scroll_area.updateGeometry()

    def _build_center_workspace(self) -> QWidget:
        """Build the central answers/chat workspace."""
        panel = PixelPanel()
        panel.set_backdrop(theme.background_image())  # None in the classic theme
        panel.setMinimumWidth(0)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 4, 12, 10)
        layout.setSpacing(10)

        # Unified top selector/search bar: visually one cream control like the mockup,
        # while preserving the existing combo, search input and button attributes.
        top_bar_frame = QFrame()
        top_bar_frame.setObjectName("UnifiedSearchBar")
        top_bar_frame.setMinimumWidth(360)
        top_bar_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_bar_frame.setMinimumHeight(54)
        top_bar = QHBoxLayout(top_bar_frame)
        top_bar.setContentsMargins(12, 4, 8, 4)
        top_bar.setSpacing(8)
        if not theme.is_pixel():
            top_bar_frame.setMinimumHeight(48)
            top_bar_frame.setStyleSheet(theme.NATIVE_QSS +
                "QFrame#UnifiedSearchBar { background: transparent; border: none; }")
            top_bar.setContentsMargins(4, 0, 4, 0)

        self.scope_combo = QComboBox()
        self.scope_combo.setObjectName("ScopeCombo")
        self.scope_combo.addItem(interface_text("Specific Session"), "current")
        self.scope_combo.addItem(interface_text("Any Session"), "any")
        self.scope_combo.setCurrentIndex(1)
        self._refresh_folder_scope_items()
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.scope_combo.activated.connect(self._activate_folder_scope)
        self.scope_combo.setMinimumHeight(46 if theme.is_pixel() else 40)
        self.scope_combo.setMinimumWidth(140)
        self.scope_combo.setMaximumWidth(210)
        if theme.is_pixel():
            top_bar.addWidget(self.scope_combo, 0)
        else:
            scope_control = QFrame()
            scope_control.setObjectName("WorkspaceScope")
            scope_control.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#WorkspaceScope {{ border: 1px solid {theme.semantic('workspace_edge')};
                    border-radius: 11px; }}
                QLabel {{ font-size: 14px; }}
            """)
            scope_layout = QHBoxLayout(scope_control)
            scope_layout.setContentsMargins(10, 0, 3, 0)
            scope_layout.setSpacing(8)
            scope_label = QLabel("Scope")
            scope_label.setBuddy(self.scope_combo)
            scope_layout.addWidget(scope_label)
            scope_layout.addWidget(self.scope_combo)
            self.scope_combo.setAccessibleName("Scope")
            from .. import paths
            chevron_name = "icon_chevron_down_dark.svg" if theme.active() == theme.DARK else "icon_chevron_down_light.svg"
            chevron = paths.asset_path("themes", "boring_corporate", "icons", chevron_name).as_posix()
            self.scope_combo.setStyleSheet(theme.NATIVE_QSS + f"""
                QComboBox#ScopeCombo {{ background: transparent; border: 1px solid transparent;
                    padding: 0 20px 0 5px; font-size: 14px; border-radius: 6px; }}
                QComboBox#ScopeCombo:focus {{ border-color: {theme.semantic('focus')}; }}
                QComboBox#ScopeCombo::drop-down {{ subcontrol-origin: padding;
                    subcontrol-position: top right; width: 20px; border: none; }}
                QComboBox#ScopeCombo::down-arrow {{ image: url("{chevron}");
                    width: 12px; height: 12px; border: none; margin: 0; }}
            """)
            top_bar.addWidget(scope_control)
        search_row_layout = top_bar
        if not theme.is_pixel():
            top_bar.addStretch(1)
            search_field = QFrame()
            search_field.setObjectName("WorkspaceSessionField")
            search_field.setMaximumWidth(410)
            search_field.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            search_field.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#WorkspaceSessionField {{ border: 1px solid {theme.semantic('control_border')};
                    background: {theme.semantic('canvas')}; border-radius: 12px; }}
            """)
            search_row_layout = QHBoxLayout(search_field)
            search_row_layout.setContentsMargins(10, 1, 3, 1)
            search_row_layout.setSpacing(6)
            from .workspace import semantic_icon
            magnifier = QLabel()
            magnifier.setPixmap(semantic_icon("icon_search_dark.svg", "workspace_accent").pixmap(16, 16))
            search_row_layout.addWidget(magnifier)
            top_bar.addWidget(search_field, 4)

        self.session_search_input = QLineEdit()
        self.session_search_input.setObjectName("SessionSearchInput")
        self.session_search_input.setPlaceholderText("Search sessions...")
        self.session_search_input.setMinimumHeight(46 if theme.is_pixel() else 40)
        search_row_layout.addWidget(self.session_search_input, 1)
        if not theme.is_pixel():
            self.session_search_input.setMinimumWidth(60)
            self._workspace_session_date = QLabel()
            self._workspace_session_date.setStyleSheet(theme.NATIVE_QSS +
                f"color: {theme.semantic('secondary')}; font-size: 12px;")
            self._workspace_session_date.hide()
            search_row_layout.addWidget(self._workspace_session_date)

        self.session_search_button = PixelToolButton()
        self.session_search_button.setIcon(self._make_icon("icon_search_dark.svg"))
        self.session_search_button.setIconSize(QSize(28, 28))
        self.session_search_button.setText("⌕")
        self.session_search_button.setToolTip("Show all sessions")
        self.session_search_button.clicked.connect(lambda: self._show_workspace("sessions"))
        self.session_search_button.setStyleSheet("QToolButton { background: transparent; color: #071C4B; border: none; min-width: 46px; min-height: 46px; max-width: 50px; max-height: 50px; }")
        if not theme.is_pixel():
            self.session_search_button.setStyleSheet(
                corporate_button_qss("ghost", "QToolButton", 34, padding="0px"))
            self.session_search_button.setFixedSize(34, 34)
        if not theme.is_pixel():
            self.session_search_button.setIcon(semantic_icon("icon_chevron_down_dark.svg", "workspace_accent"))
            self.session_search_button.setIconSize(QSize(12, 12))
            self.session_search_button.setAccessibleName("Show all sessions")
        search_row_layout.addWidget(self.session_search_button, 0)
        self.show_all_sessions_button = self.session_search_button

        self._session_completer_map = {}
        self._session_completer_model = QStandardItemModel(self)
        self._session_completer = QCompleter(self._session_completer_model, self)
        self._session_completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self._session_completer.setMaxVisibleItems(5)
        self._session_completer.activated[QModelIndex].connect(
            lambda index: self._on_session_completer_selected(index.data(Qt.UserRole))
        )
        self._session_completer.setWidget(self.session_search_input)
        self.session_search_input.installEventFilter(self)
        self.session_search_input.textEdited.connect(self._on_workspace_session_query_edited)
        popup = self._session_completer.popup()
        popup.setAccessibleName("Session suggestions")
        popup.setMouseTracking(True)
        popup.setUniformItemSizes(True)
        popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        popup.setItemDelegate(SessionSuggestionDelegate(self.session_search_input, popup))
        background, edge = ("#071D52", "#3E6B9B") if theme.is_pixel() else (
            theme.semantic("surface"), theme.semantic("workspace_edge")
        )
        popup.setStyleSheet(theme.NATIVE_QSS + f"""
            QAbstractItemView {{ background: {background}; border: 1px solid {edge}; outline: none; }}
        """)
        if not theme.is_pixel():
            self.session_search_input.setStyleSheet(theme.NATIVE_QSS + f"""
                QLineEdit#SessionSearchInput {{ background: transparent; border: 1px solid transparent;
                    border-radius: 6px; padding: 0 3px; font-size: 14px; }}
                QLineEdit#SessionSearchInput:focus {{ border-color: {theme.semantic('focus')}; }}
            """)
        self._refresh_session_completer()

        # Keep capture controls in their own row below the scope bar.
        header_grid = QGridLayout()
        header_grid.setContentsMargins(0, 0, 0, 0)
        header_grid.setVerticalSpacing(0)
        header_grid.addWidget(self._build_mute_toggle_row(), 1, 0, (Qt.AlignRight if theme.is_pixel() else Qt.AlignLeft) | Qt.AlignTop)
        # Centred, but free to widen up to its cap: an AlignHCenter cell would
        # pin it to its size hint, which is narrower than the chat column.
        top_bar_frame.setMaximumWidth(16777215)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.addWidget(top_bar_frame, 1)
        header_grid.addLayout(search_row, 0, 0, Qt.AlignTop)
        self.workspace_header = QWidget()
        self.workspace_header.setLayout(header_grid)
        layout.addWidget(self.workspace_header, 0)

        # Tab buttons removed - keeping UI cleaner
        # Original tabs: ANSWERS and CHAT

        self._scope_label = QLabel("Scope: Any session")
        self._scope_label.setObjectName("ScopeLabel")
        self._scope_label.setAlignment(Qt.AlignCenter)
        self._scope_label.setStyleSheet("color: #0078d4; font-weight: bold;")
        self._scope_label.setVisible(True)
        # "📄 N documents" (BU150): beside the label, only for a Specific
        # Session that has documents.
        self._documents_chip = PixelDocumentsChip()
        self._documents_chip.clicked.connect(self._open_scoped_session_documents)
        scope_row = QHBoxLayout()
        scope_row.setContentsMargins(0, 0, 0, 0)
        scope_row.addStretch(1)
        scope_row.addWidget(self._documents_chip)
        scope_row.addStretch(1)
        if theme.is_pixel():
            top_bar.insertWidget(0, self._scope_label, 1)
        self._scope_label.setMinimumWidth(100)
        self._scope_label.setWordWrap(True)
        self._scope_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._scope_label.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.scope_combo.setMinimumWidth(180)
        self.scope_combo.setMaximumWidth(420)
        self.scope_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.scope_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.scope_combo.setMinimumContentsLength(16)
        if theme.is_pixel():
            self.session_search_input.setMaximumWidth(220)
        else:
            self.scope_combo.setMinimumWidth(135)
            self.scope_combo.setMaximumWidth(175)
            self.scope_combo.setMinimumHeight(36)
            self.session_search_input.setMinimumHeight(34)
        self.scope_combo.setItemText(0, "Current session")
        self.scope_combo.setItemText(1, "Any session")
        clear_scope = QPushButton("Clear")
        if not theme.is_pixel():
            clear_scope.setStyleSheet(corporate_button_qss("ghost", "QPushButton", 34, padding="0 8px", font_px=14)
                + f"QPushButton:enabled {{ color: {theme.semantic('workspace_accent')}; }}")
        self.workspace_clear_scope = clear_scope
        clear_scope.setToolTip("Search across any session, including while recording")
        clear_scope.clicked.connect(self._clear_scope)
        top_bar.addWidget(clear_scope)
        layout.addLayout(scope_row)
        self.workspace_session_heading = QLabel()
        self.workspace_session_heading.setStyleSheet('font-size: 21px; font-weight: 600;')
        self.workspace_session_heading.setWordWrap(True)
        self.workspace_session_heading.hide()
        layout.addWidget(self.workspace_session_heading)
        self.chat_name_label = QLabel("New conversation")
        self.chat_name_label.setStyleSheet("font-size: 12px;")
        self.chat_name_label.hide()

        self.session_name_label = QLabel("Session Name:")
        self.session_name_label.setVisible(False)
        self.session_name_input = QLabel("New Session")
        self.session_name_input.setVisible(False)

        self.status_label = QLabel("Ready")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setObjectName("ScopeLabel")
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        self._answer_scroll_area = QScrollArea()
        self._answer_scroll_area.setWidgetResizable(True)
        self._answer_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._answer_container = QWidget()
        self._answer_layout = QVBoxLayout(self._answer_container)
        self._answer_layout.setSpacing(20)
        self._answer_layout.setContentsMargins(38, 16, 38, 16)
        self._answer_layout.addStretch()
        self._answer_scroll_area.setWidget(self._answer_container)
        if not theme.is_pixel():
            self._answer_layout.setSpacing(16)
        # Same pinning as the transcript stream: follow the bottom while the
        # user is there, re-pinning once the new bubble has its real height.
        self._answer_autoscroll = True
        self._answer_scroll_area.verticalScrollBar().valueChanged.connect(
            self._on_answer_scroll_changed
        )
        self._answer_scroll_area.verticalScrollBar().rangeChanged.connect(
            self._on_answer_range_changed
        )
        layout.addWidget(self._answer_scroll_area, 1)
        self.answer_display = None

        input_bar = QFrame()
        self.chat_input_bar = input_bar
        input_bar.setObjectName("ChatInputBar")
        input_bar.setMinimumWidth(0)
        input_bar.setMaximumWidth(self._center_control_max_width)
        input_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        input_bar.setMinimumHeight(64)
        input_layout = QHBoxLayout(input_bar)
        input_layout.setContentsMargins(16, 7, 12, 7)
        input_layout.setSpacing(8)
        if not theme.is_pixel():
            # A 60px pill: radius 30 in the theme QSS needs this exact height.
            input_bar.setFixedHeight(60)
            input_bar.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#ChatInputBar {{ background: {theme.semantic('canvas')};
                    border: 1px solid {theme.semantic('control_border')}; border-radius: 14px; }}
            """)
            input_layout.setContentsMargins(7, 6, 6, 6)
            input_layout.setSpacing(6)

        self.question_input = PixelChatInput()
        self.question_input.setObjectName("QuestionInput")
        self.question_input.setPlaceholderText("Ask…")
        self.question_input.setAccessibleName("Ask a question")
        self.question_input.setMinimumWidth(84)
        self.question_input.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        if theme.is_pixel():
            self.question_input.setFixedHeight(50)
        else:
            self.question_input.setMinimumHeight(48)
            self.question_input.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.question_input.submitted.connect(self._on_ask_clicked)
        input_layout.addWidget(self.question_input, 1)

        self.agent_combo = QComboBox()
        self.agent_combo.setObjectName("AgentCombo")
        # The answer modes from Settings > AI > Answer modes (Research Helper,
        # Concise Helper, ... and the user's own); the choice is remembered.
        self._fill_answer_mode_combo(self.agent_combo)
        self.agent_combo.currentIndexChanged.connect(self._on_agent_combo_changed)
        # A compact, background-less agent label + chevron hugging the bar's
        # right edge, sized to its text rather than a fixed 140px block.
        self.agent_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.agent_combo.setFixedHeight(34)
        self.agent_combo.setMinimumWidth(124)
        self.agent_combo.setMaximumWidth(155)
        self.agent_combo.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.agent_combo.setCursor(Qt.PointingHandCursor)
        self.agent_combo.setToolTip("How the answer is written - edit these in Settings > AI > Answer modes")
        input_layout.addWidget(self.agent_combo, 0, Qt.AlignVCenter | Qt.AlignRight)

        self.ask_button = PixelButton("Ask")
        self.ask_button.clicked.connect(self._on_ask_clicked)
        self.ask_button.setVisible(False)
        input_layout.addWidget(self.ask_button, 0)

        # Boring Corporate (BU157): a round send button closes the pill, as
        # in a chat app. It asks exactly like Ctrl+Enter does.
        self.send_button = None
        if not theme.is_pixel():
            self.send_button = QToolButton()
            self.send_button.setObjectName("SendButton")
            self.send_button.setText("→")
            self.send_button.setAccessibleName("Send question")
            self.send_button.setIconSize(QSize(18, 18))
            self.send_button.setFixedSize(36, 36)
            self.send_button.setCursor(Qt.PointingHandCursor)
            self.send_button.setToolTip("Send (Ctrl+Enter)")
            self.send_button.setStyleSheet(
                corporate_button_qss("primary", "QToolButton#SendButton", 36, padding="0px")
                + f"""QToolButton#SendButton:enabled:!hover:!pressed {{
                    background: {theme.semantic('workspace_primary')};
                    color: {theme.semantic('workspace_on_primary')}; border-radius: 10px; }}
                QToolButton#SendButton:disabled {{ border-radius: 10px; }}""")
            self.send_button.clicked.connect(self._on_ask_clicked)
            self.question_input.textChanged.connect(self._sync_send_button)
            input_layout.addWidget(self.send_button, 0, Qt.AlignVCenter)
            self._sync_send_button()

        self.detach_assistant_button = PixelButton("Detach")
        self.detach_assistant_button.clicked.connect(lambda: self._open_companion(view='chat'))
        self.detach_assistant_button.setVisible(False)
        input_layout.addWidget(self.detach_assistant_button, 0)

        # Keep the cleaned visual bar usable without the visible Ask button.
        self.ask_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.question_input)
        self.ask_shortcut.activated.connect(self._on_ask_clicked)
        self.ask_enter_shortcut = QShortcut(QKeySequence("Ctrl+Enter"), self.question_input)
        self.ask_enter_shortcut.activated.connect(self._on_ask_clicked)

        # Fixed-width horizontal container for input bar
        input_bar_container = QHBoxLayout()
        input_bar_container.setContentsMargins(0, 0, 0, 0)
        # Let the composer use the full narrow pane. Side spacers center it
        # once the bar reaches its maximum width.
        input_bar_container.addStretch()
        input_bar_container.addWidget(input_bar, 1)
        input_bar_container.addStretch()
        if not theme.is_pixel():
            self._build_empty_chat_state(layout)
        layout.addLayout(input_bar_container, 0)
        self.chat_calendar = QWidget()
        self.chat_calendar.setLayout(QVBoxLayout())
        self.chat_calendar.layout().setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.chat_calendar)
        self.chat_calendar.hide()
        self._chat_agenda_layout = layout
        self.home_actions = QWidget()
        actions = QHBoxLayout(self.home_actions)
        actions.addStretch()
        home_buttons = []
        for label, callback in (("Record", self._on_play_stop_clicked),
                                ("Import", self._home_import),
                                ("Search sessions", lambda: self._show_workspace("sessions"))):
            button = QPushButton(label)
            button.setMinimumHeight(38)
            if label == "Record" and not theme.is_pixel():
                button.setStyleSheet(corporate_button_qss("primary", "QPushButton", 38, font_px=14)
                    + f"""QPushButton:enabled:!hover:!pressed {{
                        background: {theme.semantic('workspace_primary')};
                        color: {theme.semantic('workspace_on_primary')}; border-radius: 9px; }}""")
            button.ensurePolished()
            button.setMinimumWidth(max(95, button.sizeHint().width() + 12))
            button.clicked.connect(callback)
            actions.addWidget(button)
            home_buttons.append(button)
        actions.addStretch()
        self._home_action_reflow = ResponsiveActionRow(self.home_actions, actions, home_buttons)
        layout.addWidget(self.home_actions)
        self.home_actions.setVisible(self._chat_is_empty())
        self.chat_input_bar.setFixedHeight(88 if self._chat_is_empty() else 68)
        if not theme.is_pixel():
            layout.addWidget(self._empty_chat_bottom, 3)

        self.candidate_group = PixelPanel(inner=True)
        candidate_layout = QVBoxLayout(self.candidate_group)
        candidate_layout.setContentsMargins(10, 10, 10, 10)
        self._candidate_title = PixelSectionTitle("SELECT A SESSION")
        candidate_layout.addWidget(self._candidate_title)
        self._candidate_list_widget = QListWidget()
        self._candidate_list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        self._candidate_list_widget.setMaximumHeight(112)
        self._candidate_list_widget.itemClicked.connect(self._on_candidate_selected)
        candidate_layout.addWidget(self._candidate_list_widget)
        self.use_candidate_button = PixelButton("Use Selected Session")
        self.use_candidate_button.clicked.connect(self._on_use_candidate_clicked)
        self.use_candidate_button.setEnabled(False)
        candidate_layout.addWidget(self.use_candidate_button)
        self.candidate_group.setVisible(False)
        layout.addWidget(self.candidate_group)

        # App Logs widget - muestra solo el último log (una línea)
        self.app_logs_container = QWidget()
        self.app_logs_container.setObjectName("AppLogsContainer")
        self.app_logs_container.setMaximumWidth(1620)
        self.app_logs_container.setMinimumHeight(30)
        # Hiding the log line must not move the chat bar: keep its slot.
        retain = self.app_logs_container.sizePolicy()
        retain.setRetainSizeWhenHidden(True)
        self.app_logs_container.setSizePolicy(retain)
        self.app_logs_layout = QVBoxLayout(self.app_logs_container)
        self.app_logs_layout.setContentsMargins(0, 0, 0, 0)
        self.app_logs_layout.setSpacing(0)
        self.app_logs_layout.addStretch()

        # Establecer fuente un poco más pequeña
        log_font = QFont("Courier New")
        log_font.setPointSize(10)
        log_font.setBold(True)
        self.app_logs_container.setFont(log_font)

        layout.addWidget(self.app_logs_container, 0, Qt.AlignBottom | Qt.AlignHCenter)
        # The menu action was restored from preferences before this existed.
        self._apply_app_logs_visibility(self.show_app_logs_action.isChecked())

        # Almacenar mensajes de log para referencia (solo guardamos el último)
        self._app_logs_messages = []

        return panel

    # ---- Boring Corporate empty chat (BU157) ---------------------------------

    def _build_empty_chat_state(self, layout):
        """"Where should we begin?" over the input pill, both centred in the
        column while the chat is empty, as in a chat app's start page.

        Two expanding spacers around the heading and the input bar push them
        to the middle; they and the heading are shown only while the answers
        list holds no message, and the answers area is hidden meanwhile.
        """
        self._empty_chat_top = QWidget()
        self._empty_chat_top.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self._empty_chat_heading = QLabel(self._home_greeting())
        self._empty_chat_heading.setWordWrap(True)
        self._empty_chat_heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._empty_chat_heading.setAlignment(Qt.AlignCenter)
        self._empty_chat_heading.setStyleSheet(theme.NATIVE_QSS + (
            f"QLabel {{ color: {theme.semantic('text')}; background: transparent; border: none;"
            f" font-family: '{theme.display_font_family()}'; font-size: 25px;"
            " font-weight: 600; padding-bottom: 25px; }"))
        self._empty_chat_bottom = QWidget()
        self._empty_chat_bottom.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        layout.addWidget(self._empty_chat_top, 2)
        layout.addWidget(self._empty_chat_heading, 0)
        self._answer_container.installEventFilter(self)
        self._empty_chat_shown = None
        self._sync_empty_chat_state()

    def _chat_is_empty(self) -> bool:
        # Children, not layout items: rows are reparented into the container
        # before the layout lists them, and a cleared row stays a child until
        # its deleteLater runs - ChildAdded / ChildRemoved bracket both.
        container = getattr(self, '_answer_container', None)
        if container is None:
            return False
        return not any(isinstance(child, QWidget) and not child.isWindow()
                       for child in container.children())

    def _sync_empty_chat_state(self):
        if getattr(self, '_empty_chat_heading', None) is None:
            return
        empty = self._chat_is_empty()
        if empty == self._empty_chat_shown:
            return
        self._empty_chat_shown = empty
        if hasattr(self, 'home_actions'):
            self.home_actions.setVisible(empty)
        if hasattr(self, "chat_calendar"):
            self.chat_calendar.setVisible(empty and self.chat_calendar.layout().count() > 0)
        if hasattr(self, "chat_agenda"):
            self._refresh_chat_agenda(fetch=False)
        if hasattr(self, "chat_input_bar"):
            self.chat_input_bar.setFixedHeight(88 if empty else 68)
        self._answer_scroll_area.setVisible(not empty)
        self._empty_chat_top.setVisible(empty)
        self._empty_chat_heading.setVisible(empty)
        self._empty_chat_bottom.setVisible(empty)

    def _sync_send_button(self):
        if self.send_button is not None:
            self.send_button.setEnabled(bool(self.question_input.toPlainText().strip()))

    @staticmethod
    def _make_inserted_caption(alignment) -> QLabel:
        """Small muted "Inserted Transcript" label under a transcripts title
        (BU138 main panel, BU139 detached window). Starts hidden."""
        caption = QLabel("Inserted Transcript")
        caption.setAlignment(alignment)
        caption.setStyleSheet(
            "QLabel { color: #7E8FC2; background: transparent; border: none; }"
        )
        font = QFont("Courier New")
        font.setPointSize(9)
        font.setBold(True)
        caption.setFont(font)
        caption.setVisible(False)
        return caption


    

    def _add_filter_actions(self, menu: QMenu, combo: QComboBox, current: str):
        """One checkable action per filter option; choosing one selects it in ``combo``."""
        for value, label in self._transcript_filter_options():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(current == value)
            action.triggered.connect(
                lambda _checked=False, v=value: combo.setCurrentIndex(max(combo.findData(v), 0)))


    def _create_status_bar(self):
        """Create the status bar."""
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage('Ready')
        self.status_bar.hide()
        self._perf_label = QLabel('')
        self.status_bar.addPermanentWidget(self._perf_label)
        self._perf_timer = QTimer(self)
        self._perf_timer.setInterval(2000)
        self._perf_timer.timeout.connect(self._update_perf_readout)
        self._perf_meter = None
        self._apply_perf_readout()

    def _apply_perf_readout(self):
        """Show or hide the optional Performance readout (BU182)."""
        from .. import perf_monitor
        on = bool(self._get_preference('show_performance_readout', False))
        self._perf_label.setVisible(on)
        if on:
            if self._perf_meter is None:
                self._perf_meter = perf_monitor.CpuMeter()
            self.status_bar.show()
            self._update_perf_readout()
            self._perf_timer.start()
        else:
            self._perf_timer.stop()
            self.status_bar.hide()

    def _update_perf_readout(self):
        from .. import perf_monitor
        text, tip = perf_monitor.readout(self._perf_meter or perf_monitor.CpuMeter())
        self._perf_label.setText(text)
        self._perf_label.setToolTip(tip)

    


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
        bubble_layout.setContentsMargins(10, 8, 10, 8)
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
            bubble_frame.setStyleSheet("""
                QFrame {
                    background-color: #E3F2FD;
                    border-radius: 10px;
                    border: 1px solid #90CAF9;
                }
            """)
        else:
            bubble_frame.setStyleSheet("""
                QFrame {
                    background-color: #E8F5E9;
                    border-radius: 10px;
                    border: 1px solid #A5D6A7;
                }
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
    
    


    @staticmethod
    def _mark_suggested_voices(session_id, transcripts) -> None:
        """BU197: unnamed speakers whose voice matches a remembered person show
        that name followed by "(suggested)"."""
        from ..diarization import voiceprints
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

    def _add_app_log(self, message: str, is_error: bool = False):
        """Add a log message to the app logs widget (shows only the last message).

        Args:
            message: The log message to display
            is_error: Whether this is an error message (not used - same style for all)
        """
        if not hasattr(self, 'app_logs_layout'):
            return

        # Remove previous log message (only keep one)
        while self._app_logs_messages:
            old_log = self._app_logs_messages.pop()
            old_log.deleteLater()

        # Create log message as clickable label
        log_label = QPushButton(message)
        log_label.setObjectName("AppLogMessage")
        log_label.setCursor(Qt.PointingHandCursor)
        log_label.setFlat(True)

        # Mismo estilo: Courier New 10pt bold
        log_label.setStyleSheet("""
            QPushButton#AppLogMessage {
                color: #FFF0BF;
                background: transparent;
                border: none;
                text-align: left;
                padding: 0px 4px;
                font-family: 'Courier New';
                font-size: 10pt;
                font-weight: bold;
            }
            QPushButton#AppLogMessage:hover {
                background: transparent;
            }
            QPushButton#AppLogMessage:pressed {
                background: transparent;
            }
        """)
        if not theme.is_pixel():
            log_label.setStyleSheet(theme.NATIVE_QSS + """
                QPushButton#AppLogMessage {
                    color: #8F8F8F; background: transparent; border: none;
                    text-align: left; padding: 0px 4px; font-size: 12px; font-weight: 400;
                }
                QPushButton#AppLogMessage:hover { color: #B4B4B4; }
            """)

        # Make it clickable to hide
        log_label.clicked.connect(lambda: self._hide_app_log(log_label))

        # Insert before the stretch
        self.app_logs_layout.insertWidget(self.app_logs_layout.count() - 1, log_label)

        # Store reference
        self._app_logs_messages.append(log_label)

    def _hide_app_log(self, log_label):
        """Hide a log message when clicked."""
        log_label.hide()
        if log_label in self._app_logs_messages:
            self._app_logs_messages.remove(log_label)
    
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

    def _register_answer_modes(self):
        """Answer with the modes from Settings > AI > Answer modes: the answer
        box sends a mode id as its agent id."""
        service = getattr(self, 'assistant_service', None)
        if service is None or not hasattr(service, 'set_answer_modes'):
            return
        from ..assistant.answer_modes import agent_registry
        service.set_answer_modes(agent_registry(self._read_preferences()))

    def _fill_answer_mode_combo(self, combo):
        """Fill an answer box's dropdown with the answer modes, the chosen one selected."""
        from ..assistant.answer_modes import default_mode_id, load_modes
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
            from ..assistant.answer_modes import DEFAULT_PREF
            self._update_preferences({DEFAULT_PREF: mode_id})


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
    
    # ------------------------------------------------ meeting detection (BU202)

    def _init_meeting_detector(self, banner_layout):
        """Offer to record when a call app starts using the microphone."""
        from .meeting_detector import MeetingPrompt, MeetingWatcher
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
        from .meeting_detector import APP_NAMES
        if self._meeting_is_recording():
            return False
        item = self._running_calendar_item()
        if item is not None:
            from .workspace.agenda import occurrence_for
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
    


    # ---- BU110: live screenshot viewing, capture hotkey, clipboard snips ----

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
    
    # =========================
    # Companion window (BU223)
    # =========================


    def _show_startup_window(self):
        # Each launch begins with one main window, regardless of the last session.
        self.dock_workspace.apply(['Chat'])
        self.dock_workspace.suspended = None
        self._raise_main_window()


    def _quit_chronicle(self):
        self._quit_requested = True
        self.close()


    def _raise_main_window(self):
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()


    
    
    
    


    def _restart_app(self):
        """Close Chronicle and start it again (BU129).

        Goes through the normal close, so an active session still asks before
        stopping; if the user keeps it, nothing restarts.
        """
        self.restart_requested = True
        if not self.close():
            self.restart_requested = False
            return
        QApplication.quit()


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

    # ---- BU150: document badge ----------------------------------------------


    # ---- BU109: screenshot citations ----------------------------------------


    # ---- BU093: in-chat scope switch prompt ---------------------------------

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

    def _add_scope_offer_to_detached_conversation(self, offer, candidates=None):
        """Mirror the scope switch prompt in the detached window using its own
        plainer QFrame bubble style and plain QPushButtons (BU093).
        """
        prompt_text = format_scope_offer_prompt(offer.session_name, offer.start_time)
        candidates = list(candidates or [])

        frame = QFrame()
        frame.setFrameShape(QFrame.StyledPanel)
        frame.setStyleSheet(
            "QFrame { background-color: #E3F2FD; border-radius: 10px; border: 1px solid #90CAF9; }"
        )
        v = QVBoxLayout(frame)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)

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
            "QPushButton { color: #1565C0; background: transparent; border: none;"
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
            from ..rag.router import invalidate_profile_cache
            invalidate_profile_cache()
        except Exception:
            logger.debug("Could not invalidate RAG profile cache", exc_info=True)

    def _on_reindex_error(self, message: str):
        self._reindex_action.setEnabled(True)
        self._on_status_update(f"Reindex failed: {message}", is_error=True)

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
                self._scope_label.setStyleSheet("color: #0078d4; font-weight: bold;")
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
    
    # ------------------------------------------------------------------
    # "All Sessions" browser window
    # ------------------------------------------------------------------
    _ALL_SESSIONS_MENU_QSS = """
        QMenu {
            background-color: #071D52;
            border: 2px solid #3A67C7;
            color: #FFF0BF;
            padding: 5px;
            font-family: "Courier New";
            font-size: 13px;
        }
        QMenu::item { padding: 6px 24px 6px 14px; border-radius: 4px; }
        QMenu::item:selected { background-color: #315DB1; }
        QMenu::item:disabled { color: #5E75A8; }
        QMenu::separator { height: 1px; background: #254D9C; margin: 5px 6px; }
    """

    _ALL_SESSIONS_DIALOG_QSS = """
        QDialog#AllSessionsDialog { background: #061946; }
        QLabel#AllSessionsMuted {
            color: #8EA7D8; font-family: "Courier New"; font-size: 9pt;
        }
        QProgressBar#AllSessionsProgress {
            background: #071D52; border: 2px solid #254D9C; border-radius: 5px;
        }
        QProgressBar#AllSessionsProgress::chunk { background: #E37C25; border-radius: 2px; }
        QLineEdit#AllSessionsFilter {
            border-radius: 6px;
            padding: 5px 10px;
            min-height: 22px;
            font-family: "Courier New";
            font-size: 10pt;
            font-weight: 700;
        }
        QLineEdit#AllSessionsFilter:focus { border: 2px solid #FFEFC1; }
        QPushButton#AllSessionsUpload, QPushButton#AllSessionsUploadTranscript,
        QPushButton#AllSessionsClose {
            border-radius: 5px;
            padding: 0px 16px;
            font-family: "Courier New";
            font-size: 9.5pt;
            font-weight: 700;
        }
        QPushButton#AllSessionsUpload, QPushButton#AllSessionsUploadTranscript {
            color: #071846;
            background: #E37C25;
            border: 2px solid #F4A25C;
        }
        QPushButton#AllSessionsUpload:hover,
        QPushButton#AllSessionsUploadTranscript:hover { background: #EE8C38; }
        QPushButton#AllSessionsUpload:pressed,
        QPushButton#AllSessionsUploadTranscript:pressed { background: #C8661A; border-color: #E37C25; }
        QPushButton#AllSessionsClose {
            color: #FFF0BF;
            background: transparent;
            border: 2px solid #3A67C7;
        }
        QPushButton#AllSessionsClose:hover { background: #274F9B; }
        QPushButton#AllSessionsClose:pressed { background: #1E3F82; }
    """

    # (key, label) for the segmented filter above the card list.
    _ALL_SESSIONS_FILTERS = (
        ("all", "All"),
        ("needs_transcript", "Needs transcript"),
        ("needs_summary", "Needs summary"),
    )

    def _apply_light_card_state(self, card, session_id, waiting=None):
        """A Light session's Transcript chip: waiting, or progress (BU180)."""
        manager = self.session_manager
        percent = manager.processing_progress(session_id)
        if waiting is None:
            waiting = manager.light_waiting_ids()
        if percent is not None:
            card.transcript_chip.set_state('busy', f'Transcribing… {percent}%')
        elif session_id in waiting:
            card.transcript_chip.set_state('busy', 'Transcribe later')
            card.transcript_chip.setToolTip(
                'Light mode: transcribed automatically when the condition in '
                'Settings > Storage & Performance > Processing mode is met.')

    def _live_session_state(self):
        """``(session_id, "recording" | "paused")`` for the session being
        captured right now, or None. Read from the in-memory session manager,
        not the DB ``status`` column, which can be left "active" by a crash."""
        current = getattr(self.session_manager, 'current_session', None)
        if current is None:
            return None
        if current.status == Session.STATUS_ACTIVE:
            return (current.id, 'recording')
        if current.status == Session.STATUS_PAUSED:
            return (current.id, 'paused')
        return None

    def _load_sessions_for_browser(self) -> list:
        """All sessions, newest first, with the stored status flags reconciled
        against the transcripts / summaries that actually exist.

        One EXISTS-based query for the whole list (list_sessions_with_flags)
        instead of a get_transcripts()/get_summaries() round trip per
        session - the previous version fetched every transcript row of every
        session just to check whether the list was non-empty.
        """
        sessions = self.session_manager.db.list_sessions_with_flags()
        for session in sessions:
            if session.get('transcription_status', 'none') == 'none' and session['has_transcripts']:
                session['transcription_status'] = 'transcribed'
            if session.get('summary_status', 'none') == 'none' and session['has_summary']:
                session['summary_status'] = 'summarized'
        return sessions

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        seconds = max(0, int(seconds))
        hours, rest = divmod(seconds, 3600)
        minutes, secs = divmod(rest, 60)
        return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"

    def _session_card_meta(self, session: dict, live_state) -> str:
        """Second line of a session card: time span / duration, or live timer."""
        from datetime import datetime

        start = session.get('start_time') or 0
        end = session.get('end_time') or 0
        try:
            start_dt = datetime.fromtimestamp(start) if start else None
        except (ValueError, OSError, OverflowError):
            start_dt = None
        start_str = start_dt.strftime('%H:%M') if start_dt else 'Unknown time'

        if live_state == 'recording':
            current = self.session_manager.current_session
            began = getattr(current, 'start_time', None) or start_dt
            elapsed = (datetime.now() - began).total_seconds() if began else 0
            return f"Started {start_str}  ·  recording {self._format_elapsed(elapsed)}"
        if live_state == 'paused':
            return f"Started {start_str}  ·  paused"

        if session.get('origin') == 'text':
            day = start_dt.strftime('%d %b %Y') if start_dt else 'Unknown date'
            return f"{day}  ·  Inserted transcript"

        if start and end and end > start:
            try:
                end_str = datetime.fromtimestamp(end).strftime('%H:%M')
            except (ValueError, OSError, OverflowError):
                end_str = ''
            minutes = max(1, round((end - start) / 60))
            duration = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"
            return f"{start_str} – {end_str}  ·  {duration}" if end_str else f"{start_str}  ·  {duration}"
        return start_str

    @staticmethod
    def _session_day_label(start_time) -> str:
        """Group title for a session's day: Today / Yesterday / weekday + date."""
        from datetime import datetime, date, timedelta

        if not start_time:
            return "Undated"
        try:
            day = datetime.fromtimestamp(start_time).date()
        except (ValueError, OSError, OverflowError):
            return "Undated"
        today = date.today()
        if day == today:
            return "Today"
        if day == today - timedelta(days=1):
            return "Yesterday"
        return f"{day:%a} · {day:%b} {day.day}, {day.year}"

    def _show_all_sessions_window(self):
        """Browse every session as cards grouped by day (BU102).

        Each card shows the session's processing state, an Open button and a
        "•••" actions menu; the session being recorded right now is marked
        with a pulsing LIVE (or PAUSED) badge and a running timer.
        """
        if isinstance(getattr(self, 'sessions_explorer', None), QWidget):
            if self._workspace_name == 'sessions':
                self._refresh_workspace_sessions()
            else:
                self._show_workspace('sessions')
            return
        from datetime import datetime

        dialog = QDialog(self)
        dialog.setObjectName("AllSessionsDialog")
        dialog.setWindowTitle(interface_text("All Sessions"))
        dialog.setStyleSheet(self._ALL_SESSIONS_DIALOG_QSS)
        if not theme.is_pixel():
            # BU158: uploads are the white primary pills, Close a dark one.
            dialog.setStyleSheet(
                self._ALL_SESSIONS_DIALOG_QSS
                + corporate_button_qss("primary", "QPushButton#AllSessionsUpload", 32)
                + corporate_button_qss("primary", "QPushButton#AllSessionsUploadTranscript", 32)
                + corporate_button_qss("secondary", "QPushButton#AllSessionsClose", 32))
        dialog.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        dialog.setSizeGripEnabled(True)
        dialog.setMinimumSize(700, 460)
        dialog.resize(getattr(self, '_all_sessions_window_size', None) or QSize(920, 640))
        self._all_sessions_dialog = dialog

        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = PixelPanel()
        outer.addWidget(panel)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        # Title row: heading on the left, counts on the right.
        title_row = QHBoxLayout()
        title_row.addWidget(PixelSectionTitle("ALL SESSIONS"), 1)
        count_label = QLabel()
        count_label.setObjectName("AllSessionsMuted")
        count_label.setTextFormat(Qt.RichText)
        title_row.addWidget(count_label, 0)
        export_folder_btn = QPushButton("Export Folder…")
        export_folder_btn.setToolTip("Save a folder’s sessions as a ZIP of Markdown files")
        export_folder_btn.clicked.connect(lambda: self._export_folder(dialog))
        title_row.addWidget(export_folder_btn, 0)
        open_items_btn = QPushButton("Open action items")
        open_items_btn.setToolTip("Everything still to do across your sessions")
        open_items_btn.clicked.connect(lambda: self._open_action_items(None, "", dialog))
        title_row.addWidget(open_items_btn, 0)
        study_folder_btn = QPushButton("Study Folder…")  # BU199
        study_folder_btn.setToolTip("Make a study guide, flashcards and practice questions from a course folder")
        study_folder_btn.clicked.connect(lambda: self._study_folder(dialog))
        title_row.addWidget(study_folder_btn, 0)
        layout.addLayout(title_row)

        # Filter row: free-text search plus the segmented status filter.
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        search = QLineEdit()
        search.setObjectName("AllSessionsFilter")
        search.setPlaceholderText("Search by name or date…")
        search.setClearButtonEnabled(True)
        filter_row.addWidget(search, 1)
        filter_group = QButtonGroup(dialog)
        filter_group.setExclusive(True)
        for key, label in self._ALL_SESSIONS_FILTERS:
            chip = pixel_filter_chip(label)
            chip.setProperty("filterKey", key)
            chip.setChecked(key == getattr(self, '_all_sessions_filter', 'all'))
            filter_group.addButton(chip)
            filter_row.addWidget(chip, 0)
        if filter_group.checkedButton() is None:
            filter_group.buttons()[0].setChecked(True)
        # BU190: the tag being filtered on; click its ✕ to clear it.
        tag_filter_btn = QPushButton()
        tag_filter_btn.setToolTip("Show sessions with any tag again")
        tag_filter_btn.hide()
        filter_row.addWidget(tag_filter_btn, 0)
        layout.addLayout(filter_row)

        # Scrolling column of session cards.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        list_layout = QVBoxLayout(container)
        list_layout.setContentsMargins(0, 0, 8, 4)
        list_layout.setSpacing(8)
        scroll.setWidget(container)
        # BU190: folder sidebar to the left of the cards.
        body_row = QHBoxLayout()
        body_row.setSpacing(10)
        folder_column = QVBoxLayout()
        folder_column.setSpacing(6)
        folder_sidebar = FolderSidebar()
        folder_sidebar.setFixedWidth(190)
        folder_column.addWidget(folder_sidebar, 1)
        new_folder_btn = QPushButton("+ New folder")
        new_folder_btn.setToolTip("Create a folder for a project, client or course")
        folder_column.addWidget(new_folder_btn, 0)
        body_row.addLayout(folder_column, 0)
        body_row.addWidget(scroll, 1)
        layout.addLayout(body_row, 1)

        # Bottom bar: usage hint, then upload / close. No Refresh: the list
        # already reloads after every action and whenever recording changes.
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        hint = QLabel("Double-click a card or press Open to load a session")
        hint.setObjectName("AllSessionsMuted")
        bottom_row.addWidget(hint, 1)
        # Upload progress: hidden until an upload is running.
        progress = QProgressBar()
        progress.setObjectName("AllSessionsProgress")
        progress.setRange(0, 100)
        progress.setTextVisible(False)
        progress.setFixedSize(180, 12)
        progress.hide()
        bottom_row.addWidget(progress, 0, Qt.AlignVCenter)
        upload_btn = QPushButton("Upload Audio")
        upload_btn.setObjectName("AllSessionsUpload")
        upload_btn.setToolTip("Add a WAV, iPhone (.m4a) or WhatsApp (.opus) recording as a new session and transcribe it")
        upload_transcript_btn = QPushButton("Upload Transcript")
        upload_transcript_btn.setObjectName("AllSessionsUploadTranscript")
        upload_transcript_btn.setToolTip("Add a .txt transcript as a new session and summarize it")
        close_btn = QPushButton("Close")
        close_btn.setObjectName("AllSessionsClose")
        for btn in (upload_btn, upload_transcript_btn, close_btn):
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
        bottom_row.addWidget(upload_btn, 0)
        bottom_row.addWidget(upload_transcript_btn, 0)
        bottom_row.addWidget(close_btn, 0)
        layout.addLayout(bottom_row)

        state = {
            'sessions': [],
            'cards': {},       # session_id -> PixelSessionCard (visible ones)
            'order': [],       # visible session ids, top to bottom
            'selected': None,
            'live': None,      # last seen _live_session_state()
            'busy': {},        # session_id -> (chip attribute, text) while a job runs
            'folder': getattr(self, '_all_sessions_folder', 'all'),  # BU190
            'tag': None,       # (tag id, name) filter, BU190
            'tags': {},        # session_id -> [tag dict], BU190
        }

        def open_session(session_id):
            self._select_session_by_id(session_id)
            QApplication.processEvents()
            logger.info(f"Selected session from All Sessions window: {session_id}")
            dialog.close()

        def select(session_id):
            previous = state['cards'].get(state['selected'])
            if previous is not None:
                previous.set_selected(False)
            state['selected'] = session_id
            card = state['cards'].get(session_id)
            if card is not None:
                card.set_selected(True)

        def matches(session) -> bool:
            if not session_in_folder(session, state['folder']):
                return False
            if state['tag'] is not None and state['tag'][0] not in {
                    t['id'] for t in state['tags'].get(session['id'], [])}:
                return False
            key = filter_group.checkedButton().property("filterKey")
            trans_ready = session['transcription_status'] == 'transcribed'
            sum_ready = session['summary_status'] == 'summarized'
            if key == 'needs_transcript' and trans_ready:
                return False
            if key == 'needs_summary' and (sum_ready or not trans_ready):
                return False
            needle = search.text().strip().lower()
            if not needle:
                return True
            start = session.get('start_time') or 0
            try:
                stamp = datetime.fromtimestamp(start).strftime('%Y-%m-%d %H:%M') if start else ''
            except (ValueError, OSError, OverflowError):
                stamp = ''
            return needle in session['name'].lower() or needle in stamp

        def clear_list():
            while list_layout.count():
                item = list_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
            state['cards'] = {}
            state['order'] = []

        def set_tag(tag):
            state['tag'] = (tag['id'], tag['name']) if tag else None
            tag_filter_btn.setText(f"#{tag['name']}  ✕" if tag else "")
            tag_filter_btn.setVisible(tag is not None)
            render()

        def render():
            clear_list()
            show_tags = bool(self._get_preference("show_tags_on_cards", True))
            live = state['live']
            live_id = live[0] if live else None
            sessions = state['sessions']
            visible = [s for s in sessions if matches(s)]

            total = len(sessions)
            counts = f"{total} session{'s' if total != 1 else ''}"
            if len(visible) != total:
                counts = f"{len(visible)} of {counts}"
            if live:
                dot = "#FF6B5E" if live[1] == 'recording' else "#F2B84B"
                word = "recording" if live[1] == 'recording' else "paused"
                counts += f'  ·  <span style="color:{dot};">●</span> 1 {word}'
            count_label.setText(counts)

            if not visible:
                if total and state['folder'] != 'all' and not any(
                        session_in_folder(s, state['folder']) for s in sessions):
                    message = ("No sessions in this folder yet.\n"
                               "Drag a session here, or pick this folder when you start one.")
                elif total:
                    message = "No sessions match this search or filter."
                else:
                    message = "No sessions yet.\nStart a recording and it will show up here."
                empty = QLabel(message)
                empty.setAlignment(Qt.AlignCenter)
                empty.setObjectName("AllSessionsMuted")
                empty.setStyleSheet("QLabel { padding: 40px 0; font-size: 11pt; }")
                list_layout.addWidget(empty)
                list_layout.addStretch(1)
                return

            groups = []  # [(label, [session, ...])], preserving newest-first order
            for session in visible:
                label = self._session_day_label(session.get('start_time'))
                if not groups or groups[-1][0] != label:
                    groups.append((label, []))
                groups[-1][1].append(session)

            light_waiting = self.session_manager.light_waiting_ids()  # BU180
            for label, members in groups:
                list_layout.addWidget(pixel_group_header(label, len(members)))
                for session in members:
                    session_id = session['id']
                    live_state = live[1] if session_id == live_id else None
                    card = PixelSessionCard(
                        session['name'],
                        self._session_card_meta(session, live_state),
                        session['transcription_status'] == 'transcribed',
                        session['summary_status'] == 'summarized',
                        live_state=live_state,
                        shot_count=session.get('screenshot_count', 0),
                        doc_count=session.get('document_count', 0),
                    )
                    if session.get("audio_removed_at") and not live_state:
                        card.transcript_chip.set_state("ready", "text only")
                        card.transcript_chip.setToolTip(AUDIO_REMOVED)
                    card.screenshots_requested.connect(
                        lambda sid=session_id, name=session['name']:
                        self._show_screenshots_by_session_id(sid, name))
                    card.documents_requested.connect(
                        lambda sid=session_id, name=session['name']:
                        self._open_session_documents(sid, name, dialog))
                    card.actions_button.setMenu(
                        self._build_session_actions_menu(session, card, dialog, live_state)
                    )
                    busy = state['busy'].get(session_id)
                    if busy is not None:
                        getattr(card, busy[0]).set_state('busy', busy[1])
                    self._apply_light_card_state(card, session_id, light_waiting)
                    self._apply_diarization_card_state(card, session)
                    card.progress.done.connect(
                        lambda sid=session_id: self._on_diarization_strip_done(sid))
                    card.clicked.connect(lambda sid=session_id: select(sid))
                    card.open_requested.connect(lambda sid=session_id: open_session(sid))
                    card.installEventFilter(SessionDragFilter(card, session_id))  # BU190
                    if show_tags:
                        self._add_tag_chips(card, state['tags'].get(session_id, []), set_tag)
                    list_layout.addWidget(card)
                    state['cards'][session_id] = card
                    state['order'].append(session_id)

            list_layout.addStretch(1)
            if state['selected'] in state['cards']:
                state['cards'][state['selected']].set_selected(True)

        def reload():
            state['live'] = self._live_session_state()
            try:
                state['sessions'] = self._load_sessions_for_browser()
            except Exception as e:
                logger.error(f"Failed to list sessions: {e}")
                state['sessions'] = []
            state['tags'] = self._session_tag_map()
            state['folder'] = fill_folder_sidebar(
                folder_sidebar, list(self._list_folders()), state['sessions'], state['folder'])
            render()

        def on_folder_selected(item):
            if item is None:
                return
            state['folder'] = item.data(Qt.UserRole)
            self._all_sessions_folder = state['folder']
            render()

        def on_session_dropped(session_id, folder_id):
            self._move_session_to_folder(session_id, folder_id, dialog)

        def new_folder():
            folder_id = self._create_folder(dialog)
            if folder_id is not None:
                state['folder'] = folder_id
                self._all_sessions_folder = folder_id
                reload()

        folder_sidebar.currentItemChanged.connect(lambda item, _prev: on_folder_selected(item))
        folder_sidebar.session_dropped.connect(on_session_dropped)
        folder_sidebar.customContextMenuRequested.connect(
            lambda pos: self._folder_context_menu(folder_sidebar, pos, dialog))
        new_folder_btn.clicked.connect(new_folder)
        tag_filter_btn.clicked.connect(lambda: set_tag(None))

        def on_filter_changed(button):
            self._all_sessions_filter = button.property("filterKey")
            render()

        def open_selected():
            session_id = state['selected'] if state['selected'] in state['cards'] else None
            if session_id is None and state['order']:
                session_id = state['order'][0]
            if session_id is not None:
                open_session(session_id)

        def focus_session(session_id):
            # Clear search / filter so the card is listed, then select it and
            # scroll it into view. New cards are shown and laid out over the
            # next few event-loop passes, so the scroll waits for them.
            search.clear()
            for chip in filter_group.buttons():
                chip.setChecked(chip.property("filterKey") == "all")
            self._all_sessions_filter = "all"
            reload()
            select(session_id)
            card = state['cards'].get(session_id)
            if card is not None:
                QTimer.singleShot(30, lambda: scroll.ensureWidgetVisible(card))
            return card

        # Live indicator: blink the badge, advance the timer, and rebuild the
        # list if recording starts, stops, pauses or resumes meanwhile.
        def tick():
            live = self._live_session_state()
            if live != state['live']:
                reload()
                return
            waiting = self.session_manager.light_waiting_ids()
            for sid in waiting | self.session_manager.sessions_in_progress():
                if sid in state['cards']:
                    self._apply_light_card_state(state['cards'][sid], sid, waiting)
            if not live:
                return
            card = state['cards'].get(live[0])
            if card is None:
                return
            card.live_badge.pulse()
            session = next((s for s in state['sessions'] if s['id'] == live[0]), None)
            if session is not None:
                card.set_meta(self._session_card_meta(session, live[1]))

        live_timer = QTimer(dialog)
        live_timer.setInterval(600)
        live_timer.timeout.connect(tick)

        search.textChanged.connect(lambda _text: render())
        search.returnPressed.connect(open_selected)
        filter_group.buttonClicked.connect(on_filter_changed)
        upload_btn.clicked.connect(lambda: self._upload_audio_from_all_sessions(dialog))
        upload_transcript_btn.clicked.connect(lambda: self._upload_transcript_from_all_sessions(dialog))
        close_btn.clicked.connect(dialog.close)

        # Upload progress. The bar is determinate but the work is not: it
        # creeps toward the current stage's ceiling and jumps to full when the
        # last job ends, so it reads as "working" without promising a time.
        hint_text = hint.text()
        busy_state = {'jobs': 0, 'value': 0.0, 'ceiling': 0, 'generation': 0}
        progress_timer = QTimer(dialog)
        progress_timer.setInterval(100)

        def advance_progress():
            busy_state['value'] += (busy_state['ceiling'] - busy_state['value']) * 0.05
            progress.setValue(int(busy_state['value']))

        progress_timer.timeout.connect(advance_progress)

        def busy_update(text, ceiling):
            hint.setText(text)
            busy_state['ceiling'] = ceiling

        def busy_begin(text, ceiling):
            busy_state['jobs'] += 1
            busy_state['generation'] += 1
            if busy_state['jobs'] == 1:
                busy_state['value'] = 0.0
                progress.setValue(0)
                progress.show()
                progress_timer.start()
            busy_update(text, ceiling)

        def busy_end():
            busy_state['jobs'] = max(0, busy_state['jobs'] - 1)
            if busy_state['jobs']:
                return
            progress_timer.stop()
            progress.setValue(100)
            generation = busy_state['generation']

            def finish():
                if busy_state['jobs'] == 0 and busy_state['generation'] == generation:
                    progress.hide()
                    hint.setText(hint_text)

            QTimer.singleShot(350, finish)

        def mark_busy(session_id, chip, text):
            state['busy'][session_id] = (chip, text)
            card = state['cards'].get(session_id)
            if card is not None:
                getattr(card, chip).set_state('busy', text)

        def clear_busy(session_id):
            state['busy'].pop(session_id, None)

        # Rename / delete / transcribe / summarize refresh the list in place;
        # an upload also brings its new card into view.
        dialog._reload_sessions = reload
        dialog._focus_session = focus_session
        dialog._busy_begin = busy_begin
        dialog._busy_update = busy_update
        dialog._busy_end = busy_end
        dialog._mark_busy = mark_busy
        dialog._clear_busy = clear_busy
        dialog._card_for = lambda session_id: state['cards'].get(session_id)

        def on_finished(_result):
            live_timer.stop()
            self._all_sessions_window_size = dialog.size()
            if self._all_sessions_dialog is dialog:
                self._all_sessions_dialog = None

        dialog.finished.connect(on_finished)

        reload()
        live_timer.start()
        search.setFocus()
        dialog.exec()

    def _build_session_actions_menu(self, session: dict, card, dialog: QDialog, live_state) -> QMenu:
        """Build the "•••" menu of a session card in the All Sessions window.

        Processing and deleting are disabled while the session is still being
        recorded - there is no finished audio to work on yet.
        """
        session_id = session['id']
        session_name = session['name']
        trans_ready = session['transcription_status'] == 'transcribed'
        sum_ready = session['summary_status'] == 'summarized'
        is_live = live_state is not None

        menu = QMenu(card)
        menu.setStyleSheet(self._ALL_SESSIONS_MENU_QSS)

        def run_step(chip, busy_text, runner, **extra):
            # Show progress on the card. runner() submits a background job
            # and returns at once; the chip stays busy until the job's own
            # callback refreshes this dialog with the outcome.
            chip.set_state('busy', busy_text)
            runner(session_id, None, on_done=lambda: self._refresh_all_sessions_window(dialog),
                   **extra)

        if not trans_ready:
            action = menu.addAction(
                "Transcribe" if not is_live else "Transcribe (after recording stops)",
                lambda: run_step(card.transcript_chip, "Transcribing", self._run_transcription,
                                 dialog=dialog),
            )
            has_audio = is_live or self.session_manager.session_has_audio(session_id)
            action.setEnabled(not is_live and has_audio)
            if not has_audio:
                action.setToolTip(AUDIO_REMOVED)
                menu.setToolTipsVisible(True)
        elif not sum_ready:
            action = menu.addAction(
                "Summarize" if not is_live else "Summarize (after recording stops)",
                lambda: run_step(card.summary_chip, "Summarizing", self._run_summarization),
            )
            action.setEnabled(not is_live)
        if session.get('origin') != 'text':  # an inserted transcript has no audio
            self._add_diarization_action(menu, session, dialog, is_live, trans_ready)
            self._add_keep_audio_action(menu, session)
        if sum_ready:
            menu.addAction("View summary",
                           lambda: self._show_summary_by_session_id(session_id, session_name))
        menu.addAction("View screenshots",
                       lambda: self._show_screenshots_by_session_id(session_id, session_name))
        try:
            document_count = self.session_manager.db.count_session_documents(session_id)
        except Exception:
            document_count = 0
        menu.addAction(
            f"Documents ({document_count})…" if document_count else "Documents…",
            lambda: self._open_session_documents(session_id, session_name, dialog))
        if trans_ready:  # BU198
            menu.addAction("Action items…",
                           lambda: self._open_action_items(session_id, session_name, dialog))
        if trans_ready:  # BU199
            menu.addAction("Study…", lambda: self._open_study(session_id=session_id))
        menu.addAction("Export…", lambda: self._export_session(session, dialog))
        self._add_folder_actions(menu, session, dialog)  # BU190
        menu.addAction("Rename…",
                       lambda: self._rename_session_from_dialog(session_id, session_name, dialog))
        # STATUS_PROCESSING: startup repair (SessionManager._recover_after_restart)
        # now flips a session left mid-finalize back to 'stopped', but a
        # session can still show 'processing' for a moment before that repair
        # runs - kept resumable defensively, matching resume_stopped_session.
        if not is_live and session.get('origin') != 'text' and session.get('status') in (
            Session.STATUS_STOPPED, Session.STATUS_PAUSED,
            Session.STATUS_COMPLETED, Session.STATUS_PROCESSING,
        ):
            other_live = self._live_session_state()
            resume_action = menu.addAction(
                "Resume" if not other_live else "Resume (stop current session first)",
                lambda: self._resume_session_from_all_sessions(session_id, dialog),
            )
            resume_action.setEnabled(other_live is None)
        menu.addSeparator()
        delete_action = menu.addAction(
            "Delete session" if not is_live else "Delete (stop recording first)",
            lambda: self._delete_from_all_sessions(session_id, dialog),
        )
        delete_action.setEnabled(not is_live)
        return menu

    def _add_keep_audio_action(self, menu, session):
        action = menu.addAction("Always keep this session's audio")
        action.setCheckable(True)
        action.setChecked(bool(session.get("keep_audio")))
        action.setEnabled(not session.get("audio_removed_at"))

        def toggle(checked):
            try:
                if self.session_manager.set_keep_audio(session["id"], checked):
                    self._refresh_audio_retention_cards()
                    return
            except Exception:
                logger.exception("Could not save the audio pin")
            action.setChecked(not checked)
            self._on_status_update("Could not change whether this session keeps audio. "
                                   "Refresh All Sessions and try again.", is_error=True)

        action.triggered.connect(toggle)

    def _refresh_audio_retention_cards(self):
        if hasattr(self, 'sessions_explorer'):
            self.sessions_explorer.reload()
        if self._all_sessions_dialog is not None:
            self._refresh_all_sessions_window(self._all_sessions_dialog)

    # -- folders and tags (BU190) --------------------------------------------


    def _file_new_session(self, folder_id: Optional[int]):
        """File the session the Start pop-up just started, and remember the
        folder as the default for the next one."""
        self._set_preference("new_session_folder_id", folder_id)
        session = self.session_manager.get_active_session() if self.session_manager else None
        if session is None or folder_id is None:
            return
        try:
            self.session_manager.db.set_session_folder(session.id, folder_id)
        except Exception as e:
            logger.warning(f"Could not file session {session.id} in folder {folder_id}: {e}")
            self._on_status_update("The session started, but it could not be added to the folder. "
                                   "Move it from All Sessions.", is_error=True)


    def _create_and_move(self, session_id: int, dialog):
        folder_id = self._create_folder(dialog)
        if folder_id is not None:
            self._move_session_to_folder(session_id, folder_id, dialog)


    # -- diarization (BU166, BU167) ------------------------------------------

    _DIARIZATION_POPUP_QSS = """
        QMessageBox { background: #0E2A6B; }
        QMessageBox QLabel {
            color: #FFF0BF; font-family: "Courier New"; font-size: 10pt;
        }
        QMessageBox QPushButton {
            color: #FFF0BF; background: transparent; border: 2px solid #3A67C7;
            border-radius: 5px; padding: 0px 16px; min-height: 28px;
            font-family: "Courier New"; font-size: 9.5pt; font-weight: 700;
        }
        QMessageBox QPushButton:hover { background: #274F9B; }
        QMessageBox QPushButton#DiarizationPrimary {
            color: #071846; background: #E37C25; border: 2px solid #F4A25C;
        }
        QMessageBox QPushButton#DiarizationPrimary:hover { background: #EE8C38; }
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


    def _rename_session_from_dialog(self, session_id: int, old_name: str, dialog: QDialog):
        """Prompt for a new session name and persist it."""
        new_name, ok = QInputDialog.getText(
            dialog, "Rename Session", "Session name:", text=old_name
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return
        try:
            self.session_manager.db.update_session(session_id, name=new_name)
            logger.info(f"Renamed session {session_id} to '{new_name}'")
            self._refresh_session_completer()
            self._refresh_all_sessions_window(dialog)
        except Exception as e:
            logger.error(f"Failed to rename session: {e}")
            self._on_status_update(f"Error renaming session: {e}", is_error=True)

    def _delete_from_all_sessions(self, session_id: int, dialog: QDialog):
        """Delete a session from the All Sessions window and refresh it."""
        if self._delete_session_by_id(session_id):
            self._refresh_all_sessions_window(dialog)

    def _resume_session_from_all_sessions(self, session_id: int, dialog: QDialog):
        """Resume a stopped/paused session from its All Sessions card.

        Continues recording into the same session_id (same start_time, name,
        transcripts and screenshots) rather than creating a new session.
        """
        try:
            self._cancel_session_playback()
            session = self.session_manager.resume_stopped_session(session_id)
            if not session:
                return

            self._clear_transcription_view()
            self._selected_session_id = session.id
            self.scope_combo.setCurrentIndex(0)  # "Specific Session"
            self.session_search_input.setText(session.name)
            self._search_input_shows_session = True
            self._update_scope_label()
            self._load_session_transcripts_for_current_session(allow_live=True)

            self._update_ui_state()
            self._on_status_update(f"Session '{session.name}' resumed")
            self._refresh_all_sessions_window(dialog)
            dialog.close()
        except Exception as e:
            logger.error(f"Failed to resume session: {e}")
            self._on_status_update(f"Error resuming session: {e}", is_error=True)

    def _upload_transcript_from_all_sessions(self, dialog: QDialog):
        """Import a text transcript as a new session, then summarize it (BU137).

        Mirrors the audio upload: both steps run on SessionManager's job
        thread. If the summary fails the session stays listed as "Needs
        summary" and can be retried from its "•••" menu.
        """
        start_dir = getattr(self, '_upload_transcript_dir', None) or \
            QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        patterns = ' '.join(f'*{ext}' for ext in UPLOAD_TRANSCRIPT_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(
            dialog, "Upload Transcript", start_dir,
            f"Transcripts ({patterns});;All files (*)",
        )
        if not path:
            return
        self._upload_transcript_dir = os.path.dirname(path)
        file_name = os.path.basename(path)

        self._on_status_update(f"Importing {file_name}…")
        dialog._busy_begin(f"Importing {file_name}…", 40)

        def import_done(session, error):
            def apply():
                if error is not None:
                    dialog._busy_end()
                    logger.error(f"Failed to import transcript {path}: {error}")
                    self._on_status_update(f"Could not import {file_name}: {error}", is_error=True)
                    QMessageBox.warning(dialog, "Upload Transcript", f"Could not import {file_name}.\n\n{error}")
                    return
                self._refresh_session_completer()
                dialog._mark_busy(session.id, 'summary_chip', 'Summarizing')
                dialog._focus_session(session.id)
                dialog._busy_update(f"Summarizing '{session.name}'…", 92)
                self._summarize_uploaded_session(session, dialog)
            self._post_to_ui(apply)

        self.session_manager.submit_job(
            f'import {file_name}',
            lambda: self.session_manager.import_transcript_file(path),
            import_done,
        )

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

    def _refresh_all_sessions_window(self, dialog):
        """Rebuild the All Sessions card list in place."""
        reload = getattr(dialog, '_reload_sessions', None)
        if reload is not None:
            reload()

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
                    role_label.setStyleSheet("color: #0066cc;")
                elif role == 'assistant':
                    role_label.setStyleSheet("color: #008800;")
                
                msg_layout.addWidget(role_label)
                
                # Content
                content_label = QLabel(content)
                content_label.setWordWrap(True)
                msg_layout.addWidget(content_label)
                
                messages_layout.addWidget(msg_frame)
            
            messages_layout.addStretch()
        
        list_widget.itemClicked.connect(on_selection_changed)

        dialog.exec_()

    # ------------------------------------------------------------------
    # "Search" window (sidebar "Search Chats")
    # ------------------------------------------------------------------
    _SEARCH_DIALOG_QSS = """
        QDialog#SearchDialog { background: #061946; }
        QLabel#SearchMuted {
            color: #8EA7D8; font-family: "Courier New"; font-size: 9pt;
        }
        QLabel#SearchTips {
            color: #B9C8EA; font-family: "Courier New"; font-size: 10pt;
            background: #071D52; border: 1px dashed #3A5C9E; border-radius: 6px;
            padding: 12px 14px;
        }
        QLineEdit#SearchQuery {
            border-radius: 6px;
            padding: 6px 10px;
            min-height: 26px;
            font-family: "Courier New";
            font-size: 12pt;
            font-weight: 700;
        }
        QLineEdit#SearchQuery:focus { border: 2px solid #FFEFC1; }
        QToolButton#SearchLink {
            color: #FFE9A8; background: transparent; border: none;
            font-family: "Courier New"; font-size: 9pt; font-weight: 700;
            padding: 2px 6px;
        }
        QToolButton#SearchLink:hover { color: #FFFFFF; }
        QPushButton#SearchRecent {
            color: #FFF0BF; background: #0B2762;
            border: 1px solid #254D9C; border-radius: 5px;
            padding: 7px 12px;
            font-family: "Courier New"; font-size: 10pt; font-weight: 700;
            text-align: left;
        }
        QPushButton#SearchRecent:hover { background: #12306E; border-color: #4A78D8; }
        QPushButton#SearchClose {
            color: #FFF0BF;
            background: transparent;
            border: 2px solid #3A67C7;
            border-radius: 5px;
            padding: 0px 16px;
            font-family: "Courier New";
            font-size: 9.5pt;
            font-weight: 700;
        }
        QPushButton#SearchClose:hover { background: #274F9B; }
        QPushButton#SearchClose:pressed { background: #1E3F82; }
    """

    # (key, label) for the result-kind filter; "all" shows a preview of each.
    _SEARCH_KINDS = (
        ("all", "All"),
        ("transcript", "Transcripts"),
        ("summary", "Summaries"),
        ("chat", "Chats"),
    )
    _SEARCH_LIMITS = {"transcript": 100, "summary": 40, "chat": 50}
    _SEARCH_PREVIEW = 4  # hits per kind under "All" before "Show all"
    _SEARCH_MIN_CHARS = 3  # shorter queries match nearly everything
    _RECENT_SEARCHES_MAX = 8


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
        self._detached_answer_layout.setSpacing(10)
        self._detached_answer_layout.setContentsMargins(5, 5, 5, 5)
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
    
    def closeEvent(self, event):
        """Handle window close event."""
        self._cancel_session_playback()
        companion = getattr(self, '_companion_window', None)
        quitting = getattr(self, '_quit_requested', False) or getattr(self, 'restart_requested', False)
        if companion is not None and companion.isVisible() and not quitting:
            # Keep the companion and any recording running when Home closes.
            self.hide()
            event.ignore()
            return

        # Wait for any active assistant thread to finish
        if self._assistant_thread is not None and self._assistant_thread.isRunning():
            self._assistant_thread.wait()

        # Wait for a running RAG backfill (BU091); it is resumable regardless.
        _backfill = getattr(self, "_rag_backfill_thread", None)
        if _backfill is not None and _backfill.isRunning():
            _backfill.wait()

        # Check if there's an active session
        if self.session_manager and self.session_manager.get_active_session():
            reply = QMessageBox.question(
                self,
                'Active Session',
                'There is an active session. Stop and close?',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                try:
                    # finalize=False: stop capture and flag the session for
                    # finalization, but don't transcribe/index/summarize here
                    # - that used to re-transcribe every audio file on close
                    # (loading a second copy of the model) and could block
                    # quitting for minutes. finalize_pending_sessions() picks
                    # this session up in the background on the next start.
                    self.session_manager.stop_session(finalize=False)
                except Exception:
                    pass  # Ignore errors during shutdown
                event.accept()
            else:
                self._quit_requested = False
                event.ignore()
                return

        workspace_notes = getattr(self, '_workspace_notes', None)
        if workspace_notes is not None and not workspace_notes.prepare_close(self.close):
            event.ignore()
            return
        notes = getattr(self, "_notepad", None)
        if notes is not None and not notes.prepare_close(self.close):
            event.ignore()
            return
        if notes is not None:
            self._notes_global_hotkey.unregister()
            if self._notes_dialog:
                self._notes_dialog.close()

        # Closing for real: give the capture hotkey back to the system (BU110).
        worker = getattr(self, '_playback_worker', None)
        if worker is not None:
            worker.close()
        self._capture_hotkey.unregister()
        self._notes_shutdown = True
        self._close_companion()  # BU223
        tray = getattr(self, '_notification_tray', None)
        if tray is not None:
            tray.hide()

        # Clean up session manager
        if self.session_manager:
            try:
                self.session_manager.close()
            except Exception:
                logger.debug("Session manager close failed during shutdown", exc_info=True)
        
        event.accept()
        # The database is closed now: always exit, or a windowless copy stays
        # running, keeps its timers, and every later launch just raises it.
        agenda_timer = getattr(self, '_agenda_timer', None)
        if agenda_timer is not None:
            agenda_timer.stop()
        QApplication.quit()
