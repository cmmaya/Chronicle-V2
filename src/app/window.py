from .theme import PALETTE as _C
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
from .main_window.workspace_mixin import WorkspaceMixin  # noqa: F401  (BU273)
from .main_window.assistant_mixin import AssistantMixin  # noqa: F401  (BU273)
from .main_window.detached_assistant_mixin import DetachedAssistantMixin  # noqa: F401  (BU273)
from .main_window.all_sessions_mixin import AllSessionsMixin  # noqa: F401  (BU273)
from .main_window.import_export_mixin import ImportExportMixin  # noqa: F401  (BU273)
from .main_window.sessions_mixin import SessionsMixin  # noqa: F401  (BU273)
from .main_window.capture_mixin import CaptureMixin  # noqa: F401  (BU273)
from .main_window.menus_mixin import MenusMixin  # noqa: F401  (BU273)


class MainWindow(MenusMixin, CaptureMixin, SessionsMixin, ImportExportMixin, AllSessionsMixin, DetachedAssistantMixin, AssistantMixin, WorkspaceMixin, MuteMixin, FoldersMixin, NotesMixin, SummaryMixin, SearchMixin, TranscriptMixin, PreferencesMixin, WorkspaceNavigation, QMainWindow):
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
    
    
    

    


    
    


    
    


    
    


    # --- BU119: state that used to be forgotten at every launch -------------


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


    # --- open / close / position -------------------------------------


    # --- match application ------------------------------------------


    # ---- Boring Corporate empty chat (BU157) ---------------------------------


    


    


    


    
    


    


    
    # ------------------------------------------------ meeting detection (BU202)


    
    


    # ---- BU110: live screenshot viewing, capture hotkey, clipboard snips ----


    
    # =========================
    # Companion window (BU223)
    # =========================


    
    
    
    


    
    
    

    

    # ---- BU150: document badge ----------------------------------------------


    # ---- BU109: screenshot citations ----------------------------------------


    # ---- BU093: in-chat scope switch prompt ---------------------------------


    


    


    


    


    # -- folders and tags (BU190) --------------------------------------------


    # -- diarization (BU166, BU167) ------------------------------------------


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


    
    
    
    

    # ------------------------------------------------------------------
    # "Search" window (sidebar "Search Chats")
    # ------------------------------------------------------------------
    _SEARCH_DIALOG_QSS = f"""
        QDialog#SearchDialog {{ background: {_C.BLUE_850}; }}
        QLabel#SearchMuted {{
            color: {_C.BLUE_300}; font-family: "Courier New"; font-size: 9pt;
        }}
        QLabel#SearchTips {{
            color: {_C.BLUE_200_A}; font-family: "Courier New"; font-size: 10pt;
            background: {_C.BLUE_850_C}; border: 1px dashed {_C.BLUE_600_C}; border-radius: 6px;
            padding: 12px 14px;
        }}
        QLineEdit#SearchQuery {{
            border-radius: 6px;
            padding: 6px 10px;
            min-height: 26px;
            font-family: "Courier New";
            font-size: 12pt;
            font-weight: 700;
        }}
        QLineEdit#SearchQuery:focus {{ border: 2px solid {_C.AMBER_100}; }}
        QToolButton#SearchLink {{
            color: {_C.AMBER_150_B}; background: transparent; border: none;
            font-family: "Courier New"; font-size: 9pt; font-weight: 700;
            padding: 2px 6px;
        }}
        QToolButton#SearchLink:hover {{ color: {_C.WHITE_A}; }}
        QPushButton#SearchRecent {{
            color: {_C.AMBER_150_C}; background: {_C.BLUE_800_B};
            border: 1px solid {_C.BLUE_600}; border-radius: 5px;
            padding: 7px 12px;
            font-family: "Courier New"; font-size: 10pt; font-weight: 700;
            text-align: left;
        }}
        QPushButton#SearchRecent:hover {{ background: {_C.BLUE_750_D}; border-color: {_C.BLUE_450}; }}
        QPushButton#SearchClose {{
            color: {_C.AMBER_150_C};
            background: transparent;
            border: 2px solid {_C.BLUE_500_A};
            border-radius: 5px;
            padding: 0px 16px;
            font-family: "Courier New";
            font-size: 9.5pt;
            font-weight: 700;
        }}
        QPushButton#SearchClose:hover {{ background: {_C.BLUE_600_A}; }}
        QPushButton#SearchClose:pressed {{ background: {_C.BLUE_700_B}; }}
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
