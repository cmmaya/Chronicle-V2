"""Session manager for coordinating session lifecycle and components."""
import json
import logging
import os
import queue
import sys
import time
import shutil
import threading
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Callable

from .. import paths
from ..storage import retention
from ..storage.database import Database, SESSION_ORIGIN_TEXT, TRANSCRIPT_SOURCE_INSERTED
from ..transcription.text_import import read_transcript_paragraphs
from ..audio import compactor, session_audio
from ..audio.importer import decode_audio_file, write_chunks, SAMPLE_RATE as IMPORT_SAMPLE_RATE
from ..audio_capture.chunk import AudioChunk
from ..audio_capture.core import DualSourceChunkedRecorder
from ..screenshots.capture import ScreenshotCapture
from ..transcription.processor import TranscriptionProcessor
from ..transcription.live import LiveTranscriber
from ..transcription.parakeet import get_shared_engine
from .. import perf_monitor
from ..transcription.worker import TranscriptionWorker
from ..summarization import SummaryGenerator
from ..rag.indexer import index_session_content
from ..diarization.job import DiarizationRunner

from .session import Session
from .timeline import Timeline
from ..config import SESSION, TRANSCRIPTION

logger = logging.getLogger(__name__)

# How long closing the app waits for queued live transcriptions. Whatever is
# left is transcribed from its audio file when the session is finalized on
# the next start.
CLOSE_DRAIN_SECONDS = 8.0

JobCallback = Callable[[Any, Optional[BaseException]], None]

# -- processing modes (BU180) ---------------------------------------------------
# Live: transcribe on this computer while recording. Light: record only and
# transcribe after the meeting. Live (cloud): live transcript from the cloud
# service chosen in Settings > Storage & Performance > Transcription engine.
PROCESSING_LIVE = 'live'
PROCESSING_LIGHT = 'light'
PROCESSING_LIVE_CLOUD = 'live_cloud'
PROCESSING_MODES = {
    PROCESSING_LIVE: ('Live', 'Transcript and live answers during the meeting, on this computer.'),
    PROCESSING_LIGHT: ('Light', 'Records only and transcribes when the meeting ends. Live answers are off.'),
    PROCESSING_LIVE_CLOUD: ('Live (cloud)', 'Live transcript from the cloud service set in Settings.'),
}
PROCESSING_MODE_PREFERENCE = 'processing_mode'
# When a Light session is transcribed.
LIGHT_AFTER_MEETING = 'after_meeting'
LIGHT_PLUGGED_IN = 'plugged_in'
LIGHT_IDLE = 'idle'
LIGHT_TRIGGERS = {
    LIGHT_AFTER_MEETING: 'Right after the meeting',
    LIGHT_PLUGGED_IN: 'When the laptop is plugged in',
    LIGHT_IDLE: 'When the computer is idle',
}
LIGHT_TRIGGER_PREFERENCE = 'light_mode_trigger'
LIGHT_IDLE_MINUTES_PREFERENCE = 'light_mode_idle_minutes'
DEFAULT_LIGHT_IDLE_MINUTES = 10
LIGHT_CHECK_SECONDS = 60.0
_MODE_FILE = 'processing.json'
_CLOUD_ENGINES = ('groq', 'openai', 'deepgram')


def default_processing_mode(preferences: Dict[str, Any]) -> str:
    """The mode the start pop-up preselects. Light when chosen in Settings;
    otherwise Live on the engine chosen under Transcription engine."""
    if (preferences or {}).get(PROCESSING_MODE_PREFERENCE) == PROCESSING_LIGHT:
        return PROCESSING_LIGHT
    if (preferences or {}).get('transcription_engine') in _CLOUD_ENGINES:
        return PROCESSING_LIVE_CLOUD
    return PROCESSING_LIVE


def live_engine_preferences(mode: Optional[str], preferences: Dict[str, Any]) -> Dict[str, Any]:
    """``preferences`` with the engine a session's mode asks for. A session
    without a stored mode (recorded before BU180) keeps the Settings engine."""
    prefs = dict(preferences or {})
    engine = prefs.get('transcription_engine')
    if mode == PROCESSING_LIVE:
        prefs['transcription_engine'] = 'parakeet'
    elif mode == PROCESSING_LIVE_CLOUD and engine not in _CLOUD_ENGINES:
        provider = prefs.get('transcription_cloud_provider') or 'groq'
        prefs['transcription_engine'] = provider
        prefs['transcription_model'] = (prefs.get('transcription_models') or {}).get(provider)
    return prefs


def _system_idle_seconds() -> Optional[float]:
    """Seconds since the last keyboard or mouse input, where the OS says so."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes

        class _LastInput(ctypes.Structure):
            _fields_ = [('cbSize', ctypes.c_uint), ('dwTime', ctypes.c_uint)]

        info = _LastInput()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:  # noqa: BLE001
        return None


def _system_is_quiet() -> Optional[bool]:
    """Low CPU load (Linux/macOS stand-in when input idle time is unknown)."""
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1) < 0.25
    except (AttributeError, OSError):
        return None


def _on_battery() -> Optional[bool]:
    from .settings_dialog import on_battery  # lazy: keeps Qt widgets out of import time
    return on_battery()


class _JobRunner:
    """One daemon thread that runs background jobs in submission order.

    Post-processing (transcribing, indexing, summarizing) runs here instead
    of on the UI thread, one job at a time so two jobs never compete for the
    CPU or hold two models' worth of work at once. The thread is a daemon: a
    job still waiting on the network never keeps the app from exiting, and
    interrupted finalization is picked up again on the next start.
    """

    def __init__(self, db: Database):
        self._db = db
        self._queue: "queue.Queue[Any]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._cond = threading.Condition()
        self._busy = 0

    @property
    def busy(self) -> bool:
        with self._cond:
            return self._busy > 0

    def submit(self, label: str, fn: Callable[[], Any], on_done: Optional[JobCallback] = None) -> None:
        with self._cond:
            self._busy += 1
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name='session-jobs', daemon=True)
                self._thread.start()
        self._queue.put((label, fn, on_done))

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Block until no job is running or queued. False on timeout.

        Used by SessionManager.close() so it never disconnects the database
        while a job's ``fn()`` (which owns this thread's DB connection) is
        still running - that raced and crashed the job with 'NoneType has no
        attribute cursor' before this existed.
        """
        with self._cond:
            return self._cond.wait_for(lambda: self._busy == 0, timeout=timeout)

    def _run(self) -> None:
        while True:
            label, fn, on_done = self._queue.get()
            result, error = None, None
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001 - report, keep the runner alive
                error = exc
                logger.exception(f'Background job failed: {label}')
            finally:
                # Signal "done" before on_done/release_thread_connection: a
                # waiter (close()) only needs fn() - the part that touches
                # the database - to have finished, not the callback after it.
                with self._cond:
                    self._busy -= 1
                    self._cond.notify_all()
            if on_done is not None:
                try:
                    on_done(result, error)
                except Exception:  # noqa: BLE001
                    logger.exception(f'Callback of background job failed: {label}')
            self._db.release_thread_connection()


def _parse_iso(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


class SessionManager:
    """Manages session lifecycle and coordinates all components.

    Handles session creation, component initialization, and coordinates
    the workflow between audio recording, screenshots, and transcription.

    Threading: recorders hand chunks to a single live-transcription worker
    and never wait for speech-to-text; post-processing runs on one background
    job thread. ``status_callback``, ``live_transcription_ui_callback`` and
    ``session_finalized_callback`` are therefore called from those threads
    too - a UI must marshal them onto its own thread.
    """

    def __init__(self,
                 base_path: Optional[str] = None,
                 db_path: Optional[str] = None,
                 status_callback: Optional[callable] = None,
                 live_transcription_ui_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
                 session_finalized_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None,
                 diarization_progress_callback: Optional[Callable[[int, int, str], None]] = None,
                 diarization_finished_callback: Optional[Callable[[int, bool, Optional[str]], None]] = None,
                 audio_removed_callback: Optional[Callable[[], None]] = None):
        """Initialize SessionManager.

        Args:
            base_path: Base directory for session data (default: paths.sessions_dir())
            db_path: Path to SQLite database (default: paths.db_path())
            status_callback: Optional callable for status updates
            live_transcription_ui_callback: Optional callback for live transcription results
            session_finalized_callback: Optional ``(session_id, outcome)`` callback
                fired when a stopped session's post-processing has finished
            diarization_progress_callback: Optional ``(session_id, percent, text)``
                callback while a session is being diarized (BU165)
            diarization_finished_callback: Optional ``(session_id, ok, error)``
                callback when a diarization ends; ``error`` is None on cancel
        """
        self.base_path = Path(base_path) if base_path is not None else paths.sessions_dir()
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.status_callback = status_callback
        self.live_transcription_ui_callback = live_transcription_ui_callback
        self.session_finalized_callback = session_finalized_callback

        # Initialize database
        self.db = Database(db_path if db_path is not None else str(paths.db_path()))
        self.db.connect()
        self._recover_after_restart()

        # Active session
        self._starting_session = threading.Lock()
        self.current_session: Optional[Session] = None
        self.current_timeline: Optional[Timeline] = None

        # BU118: which sources the user wants muted. Held here rather than on
        # the session so the choice can be made before a session exists - every
        # recorder this manager creates is handed this state at creation.
        self._muted_sources = {'mic': False, 'system': False}

        # Component factories (can be overridden for testing)
        self.dual_recorder_factory = DualSourceChunkedRecorder
        self.screenshot_capture_factory = ScreenshotCapture
        self.transcription_processor_factory = TranscriptionProcessor

        # VAD settings
        self.vad_threshold = 0.30  # 30% of frames must have speech
        self.vad_aggressiveness = 2  # VAD mode (0-3)

        # Background work: one thread for live transcription, one for jobs.
        self._idle_unload_seconds = TRANSCRIPTION.get('idle_unload_seconds')
        self._jobs = _JobRunner(self.db)
        self._retention_lock = threading.Lock()
        self._reclaiming_audio = set()
        self._audio_removed_callback = audio_removed_callback
        # BU180: Light sessions waiting for their trigger, and progress of the
        # session being transcribed after the meeting (percent by session).
        self._processing_progress: Dict[int, int] = {}
        self._light_lock = threading.Lock()
        self._light_submitted = set()
        self._light_stop = threading.Event()
        self._light_thread: Optional[threading.Thread] = None
        self._quiet_since: Optional[float] = None
        self.on_battery_probe: Callable[[], Optional[bool]] = _on_battery
        self.idle_seconds_probe: Callable[[], Optional[float]] = _system_idle_seconds
        self.quiet_probe: Callable[[], Optional[bool]] = _system_is_quiet
        self._worker = TranscriptionWorker(
            LiveTranscriber(engine=get_shared_engine()),
            on_result=self._on_live_result,
            on_status=self._update_status,
            on_idle=self._unload_idle_models,
        )
        self._worker.start()
        self._deferred_diarization = set()  # BU182: asked for while a meeting is recording
        self._priority_lowered = False
        self.apply_performance_preferences()
        # Diarization (BU165) is long: its own thread, so it never holds up _jobs.
        self._diarization = DiarizationRunner(
            self.db, self._get_session_path,
            on_progress=diarization_progress_callback,
            on_finished=diarization_finished_callback,
        )
        self.queue_audio_retention()

    def _recover_after_restart(self) -> None:
        """Close out sessions the last run didn't stop and drop leftovers of
        deleted sessions. Must run before any session starts."""
        try:
            repaired = self.db.repair_interrupted_sessions()
            if repaired:
                logger.info(f'Closed sessions left open by the last run: {repaired}')
            for row in self.db.list_sessions_with_flags():
                if row.get('diarization_status') == 'running':
                    self.db.set_diarization(row['id'], status='failed')
                    logger.info(f"Diarization of session {row['id']} was interrupted; marked failed")
            removed = self.db.purge_orphans()
            if any(removed.values()):
                logger.info(f'Removed rows left behind by deleted sessions: {removed}')
        except Exception as e:  # noqa: BLE001 - never block startup on housekeeping
            logger.error(f'Startup database housekeeping failed: {e}')

    def _on_audio_status(self, source: str, message: str, is_error: bool = False):
        """Surface an audio capture-health event (stream lost / restored)."""
        label = 'System audio' if source == 'system' else 'Microphone'
        self._update_status(f'{label}: {message}', is_error=is_error)

    def _update_status(self, message: str, is_error: bool = False):
        """Update status via callback and log."""
        if is_error:
            logger.error(message)
        else:
            logger.info(message)

        if self.status_callback:
            try:
                self.status_callback(message, is_error)
            except Exception as e:  # noqa: BLE001 - a UI hiccup must not break capture
                logger.warning(f'status callback raised: {e}')

    # -- live transcription ------------------------------------------------

    def _live_callback_for(self, session_id: int) -> Callable[[str, AudioChunk], None]:
        """Recorder callback that queues chunks for ``session_id``.

        The session id is bound when the recorder is created, so a chunk
        flushed while the session is stopping is still filed under it.
        """
        def queue_chunk(source: str, chunk: AudioChunk) -> None:
            self._worker.submit(session_id, source, chunk)
        return queue_chunk

    def handle_live_transcription(self, source_or_chunk, chunk=None) -> None:
        """Queue an audio chunk of the current session for live transcription.

        Returns immediately; the transcription worker transcribes it, saves
        the line and passes the result to ``live_transcription_ui_callback``.

        Args:
            source_or_chunk: Either the audio source string ('mic'/'system') or AudioChunk object
            chunk: AudioChunk object (if first arg is source string)
        """
        # Handle both calling conventions:
        # - DualSourceChunkedRecorder passes (source, chunk)
        # - ChunkedAudioRecorder passes just (chunk,)
        if chunk is not None:
            source, audio_chunk = source_or_chunk, chunk
        else:
            audio_chunk = source_or_chunk
            source = audio_chunk.source
        session = self.current_session
        if session is None:
            logger.debug(f'No current session for chunk {audio_chunk.chunk_id}; dropped')
            return
        self._worker.submit(session.id, source, audio_chunk)

    def _on_live_result(self, session_id: int, source: str, chunk: AudioChunk,
                        result: Dict[str, Any]) -> None:
        """Save a live transcription and pass it to the UI (worker thread)."""
        text = (result.get('text') or '').strip()
        if not text:
            return
        timestamp = _parse_iso(chunk.timestamp_start) or datetime.now()
        try:
            self.db.add_transcript(
                session_id=session_id,
                timestamp=timestamp,
                text=text,
                source='microphone' if source == 'mic' else 'system',
                end_timestamp=_parse_iso(chunk.timestamp_end),
                audio_file=TranscriptionProcessor.chunk_key(Path(chunk.file_path)),
            )
        except Exception as e:  # noqa: BLE001
            logger.error(f'Failed to save live transcript: {e}')

        result['source'] = source
        result['session_id'] = session_id
        if self.live_transcription_ui_callback:
            try:
                self.live_transcription_ui_callback(result)
            except Exception as e:  # noqa: BLE001
                logger.warning(f'live transcription UI callback raised: {e}')

    # -- model memory ----------------------------------------------------------

    # -- low-resource tuning (BU182) ---------------------------------------------

    def apply_performance_preferences(self) -> None:
        """Read the Storage & Performance "Background work" settings: speech
        threads, precision and graphics card (applied at the next model load), the idle
        unload time and the recording priority. Safe to call at any time."""
        from ..transcription import parakeet
        pref = self._audio_preference
        self._idle_unload_seconds = parakeet.resolve_idle_seconds(
            pref('model_idle_unload_minutes', '5'), TRANSCRIPTION.get('idle_unload_seconds'))
        check = pref('compact_model_check', None)
        check = check if isinstance(check, dict) else None
        try:
            engine = get_shared_engine()
            engine.on_notice = self._update_status  # GPU fallback, said once (BU183)
            stale = engine.configure(
                intra_threads=parakeet.resolve_threads(pref('transcription_threads', 'auto')),
                quantization=parakeet.resolve_quantization(
                    pref('compact_model', 'auto'), check, check.get('vnni') if check else None),
                use_gpu=pref('use_gpu', 'auto'))
        except Exception as e:  # noqa: BLE001 - tuning is optional
            logger.warning(f'Could not apply speed settings: {e}')
            return
        if stale:
            self.submit_job('apply speed settings', self._unload_if_stale)
        self._sync_priority()

    def _unload_if_stale(self) -> None:
        if not self._models_in_use():
            get_shared_engine().unload()  # reloads with the new settings when next needed

    def _sync_priority(self) -> None:
        """Lower Chronicle's priority while a meeting records, restore after."""
        session = self.current_session
        want = bool(session is not None and session.status == Session.STATUS_ACTIVE
                    and self._audio_preference('lower_priority_during_meetings', True))
        if want != self._priority_lowered and perf_monitor.set_low_priority(want):
            self._priority_lowered = want

    def check_compact_model(self) -> None:
        """Once, on an AVX-VNNI CPU: transcribe the built-in sample with both
        precisions and store whether compact (int8) agrees with full precision
        at least 97% (pref ``compact_model_check``). Runs on the job thread and
        only when both variants are already installed - it never downloads."""
        if self._audio_preference('compact_model', 'auto') != 'auto':
            return
        if isinstance(self._audio_preference('compact_model_check', None), dict):
            return
        self.submit_job('check compact speech model', self._run_compact_check)

    def _run_compact_check(self) -> None:
        from .. import hardware, model_manager
        from ..transcription import parakeet
        if self._models_in_use() or not hardware.probe().avx_vnni:
            return
        wanted = [m for q in (None, 'int8') for m in model_manager.required_models(q)
                  if m.name == model_manager.PARAKEET]
        if not all(model_manager.is_installed(models=[m]) for m in wanted):
            return
        result = parakeet.check_compact_precision(str(paths.asset_path('samples', 'parakeet_check.wav')))
        if result.get('reason') == 'no sample':
            return
        result['vnni'] = True
        self._store_preference('compact_model_check', result)
        self.apply_performance_preferences()

    @staticmethod
    def _store_preference(key: str, value: Any) -> None:
        try:
            path = paths.preferences_path()
            try:
                with open(path, 'r') as f:
                    prefs = json.load(f)
            except (OSError, ValueError):
                prefs = {}
            prefs[key] = value
            with open(path, 'w') as f:
                json.dump(prefs, f, indent=2)
        except OSError as e:
            logger.warning(f'Could not save {key}: {e}')

    def _models_in_use(self) -> bool:
        session = self.current_session
        if session is not None and session.status in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED):
            return True
        return self._jobs.busy or self._worker.pending() > 0

    def _unload_idle_models(self) -> None:
        """Free the speech / embedding models once nothing has needed them for
        ``TRANSCRIPTION['idle_unload_seconds']`` (runs on the worker thread).
        They reload on demand: a session start preloads the speech model."""
        idle = self._idle_unload_seconds
        if not idle or self._models_in_use():
            return
        engine = get_shared_engine()
        if engine.is_loaded() and engine.idle_seconds() >= idle:
            engine.unload()
            logger.info('Speech model unloaded after %ss idle', idle)
        try:
            from ..rag.embeddings import get_embedding_service
            embedder = get_embedding_service()
            if getattr(embedder, 'is_loaded', False) and embedder.idle_seconds() >= idle:
                embedder.unload()
                logger.info('Embedding model unloaded after %ss idle', idle)
        except Exception as e:  # noqa: BLE001
            logger.debug(f'Embedding idle check skipped: {e}')

    # -- sessions ------------------------------------------------------------------

    def _get_session_path(self, session_id: int) -> Path:
        """Get path for a session directory.

        Args:
            session_id: Database session ID

        Returns:
            Path to session directory
        """
        return self.base_path / f'session_{session_id:03d}'

    def create_session(self, name: str, enable_live_transcription: bool = True,
                       processing_mode: Optional[str] = None) -> Session:
        """Create a new session.

        Args:
            name: Session name/title
            enable_live_transcription: Whether to enable live transcription
            processing_mode: BU180 mode stored on the session; Light records
                without the transcription worker

        Returns:
            Created Session instance
        """
        now = datetime.now()

        # Create session in database
        session_id = self.db.create_session(name, now, status='active')

        # Get session path
        session_path = self._get_session_path(session_id)
        if processing_mode is not None:
            self.set_session_processing_mode(session_id, processing_mode)
        if processing_mode == PROCESSING_LIGHT:
            enable_live_transcription = False

        # Create session object
        session = Session(
            session_id=session_id,
            name=name,
            session_path=str(session_path),
            db=self.db
        )

        # Initialize components
        live_callback = self._live_callback_for(session_id) if enable_live_transcription else None
        session.dual_recorder = self.dual_recorder_factory(
            str(session_path),
            vad_aggressiveness=self.vad_aggressiveness,
            vad_threshold=self.vad_threshold,
            live_transcription_callback=live_callback,
            on_status=self._on_audio_status
        )
        self._apply_muted_sources(session)
        session.screenshot_capture = self.screenshot_capture_factory(
            str(session_path),
            db=self.db
        )
        session.transcription_processor = self.transcription_processor_factory(
            str(session_path),
            db=self.db
        )

        # Create timeline
        self.current_timeline = Timeline(session_id, now)

        self._update_status(f'Created session {session_id}: {name}')
        return session

    def import_audio_file(self, file_path: str) -> Session:
        """Create a stopped session from an uploaded recording (BU104).

        Decodes the file (WAV, iPhone .m4a, ...) into 16 kHz mono chunks in
        the new session's ``audio/mic`` folder, where the batch transcription
        pipeline picks them up. The session is named after the file and spans
        the recording's own time: its embedded creation time when present,
        else the file's modified time minus its duration. Nothing is created
        if the file can't be decoded.

        Args:
            file_path: Path to the audio file

        Returns:
            The new Session, ready for ``process_transcriptions``
        """
        path = Path(file_path)
        samples, recorded_at = decode_audio_file(path)
        if not len(samples):
            raise ValueError(f'{path.name} contains no audio')

        duration = timedelta(seconds=len(samples) / IMPORT_SAMPLE_RATE)
        start = recorded_at or datetime.fromtimestamp(path.stat().st_mtime) - duration
        end = start + duration
        name = path.stem.strip() or 'Uploaded audio'

        session_id = self.db.create_session(name, start, status=Session.STATUS_STOPPED)
        session_path = self._get_session_path(session_id)
        try:
            self.db.update_session(session_id, end_time=int(end.timestamp()))
            session = Session(session_id, name, str(session_path), db=self.db)
            session.start_time, session.end_time = start, end
            chunk_count = write_chunks(samples, session.session_path / 'audio' / 'mic', start)
        except Exception:
            self.db.delete_session(session_id)
            shutil.rmtree(session_path, ignore_errors=True)
            raise
        session.transcription_processor = self.transcription_processor_factory(
            str(session_path),
            db=self.db
        )

        self._update_status(f'Imported {path.name} as session {session_id} ({chunk_count} chunks)')
        return session

    def import_transcript_file(self, file_path: str) -> Session:
        """Create a stopped, transcribed session from a text transcript (BU136).

        One ``'inserted'`` transcript row per paragraph, ordered by a one
        second step from the file's modified time. The session is indexed but
        not summarized: the caller chains ``summarize_session``. Nothing is
        left behind if parsing or storing fails.

        Returns:
            The new Session (``origin='text'``)
        """
        path = Path(file_path)
        paragraphs = read_transcript_paragraphs(path)

        start = datetime.fromtimestamp(path.stat().st_mtime)
        name = path.stem.strip() or 'Inserted transcript'

        session_id = self.db.create_session(
            name, start, status=Session.STATUS_STOPPED,
            transcription_status='transcribed', origin=SESSION_ORIGIN_TEXT)
        session_path = self._get_session_path(session_id)
        try:
            self.db.update_session(session_id, end_time=int(start.timestamp()), needs_finalize=0)
            session = Session(session_id, name, str(session_path), db=self.db)
            session.start_time = session.end_time = start
            for i, paragraph in enumerate(paragraphs):
                self.db.add_transcript(session_id, start + timedelta(seconds=i), paragraph,
                                       TRANSCRIPT_SOURCE_INSERTED)
        except Exception:
            self.db.purge_session(session_id)
            shutil.rmtree(session_path, ignore_errors=True)
            raise

        try:
            index_session_content(self.db, session_id)
        except Exception as e:  # noqa: BLE001 - the session is still valid
            logger.exception(f'Indexing inserted session {session_id} failed')
            self._update_status(f'Indexing {path.name} failed: {e}', is_error=True)

        self._update_status(
            f'Imported {path.name} as session {session_id} ({len(paragraphs)} paragraphs)')
        return session

    def load_session(self, session_id: int, with_capture: bool = True,
                     *, enable_live_transcription: bool = True) -> Session:
        """Load an existing session from database.

        Args:
            session_id: Database session ID
            with_capture: Also build its recorder and screenshot capture (only
                needed to record into it again)
            enable_live_transcription: Attach the live callback when recording

        Returns:
            Loaded Session instance
        """
        # Get session from database
        db_session = self.db.get_session(session_id)
        if db_session is None:
            raise ValueError(f'Session {session_id} not found')
        if with_capture and self.db.is_inserted_transcript(session_id):
            raise ValueError("Inserted transcripts can't be recorded into")

        session_path = self._get_session_path(session_id)

        # Create session object
        session = Session(
            session_id=session_id,
            name=db_session['name'],
            session_path=str(session_path),
            db=self.db
        )

        # Restore timestamps
        session.start_time = datetime.fromtimestamp(db_session['start_time'])
        session.status = db_session['status']

        if db_session.get('end_time'):
            session.end_time = datetime.fromtimestamp(db_session['end_time'])

        # Initialize components
        if with_capture:
            light = self.session_processing_mode(session_id) == PROCESSING_LIGHT
            session.dual_recorder = self.dual_recorder_factory(
                str(session_path),
                vad_aggressiveness=self.vad_aggressiveness,
                vad_threshold=self.vad_threshold,
                live_transcription_callback=(self._live_callback_for(session_id)
                                             if enable_live_transcription and not light else None),
                on_status=self._on_audio_status
            )
            self._apply_muted_sources(session)
            session.screenshot_capture = self.screenshot_capture_factory(
                str(session_path),
                db=self.db
            )
            # Create timeline with session start time
            self.current_timeline = Timeline(session_id, session.start_time)
        session.transcription_processor = self.transcription_processor_factory(
            str(session_path),
            db=self.db
        )

        self._update_status(f'Loaded session {session_id}: {session.name}')
        return session

    def start_session(self, name: str, auto_record: bool = True, enable_live_transcription: bool = True,
                      processing_mode: Optional[str] = None,
                      *, prepared_session_id: Optional[int] = None) -> Session:
        """Create and start a new session.

        Args:
            name: Session name/title
            auto_record: Whether to automatically start recording
            enable_live_transcription: Whether to enable live transcription
            processing_mode: Live, Light or Live (cloud) (BU180); None keeps
                the Settings engine and stores no mode
            prepared_session_id: Start recording into an existing calendar session

        Returns:
            Started Session instance
        """
        if not self._starting_session.acquire(blocking=False):
            raise RuntimeError('A recording is already starting.')
        try:
            if self.current_session and self.current_session.status in (
                Session.STATUS_ACTIVE, Session.STATUS_PAUSED,
            ):
                raise RuntimeError('Stop the current session before starting another.')
            enable_live_transcription = enable_live_transcription and processing_mode != PROCESSING_LIGHT
            if prepared_session_id is not None:
                return self._start_prepared_session(prepared_session_id, processing_mode,
                                                    enable_live_transcription)
            session = self.create_session(name, enable_live_transcription=enable_live_transcription,
                                          processing_mode=processing_mode)
            session.start()
            self.current_session = session
            if enable_live_transcription:
                self._worker.preload()
            if auto_record:
                self.start_recording(label='main')
            self._sync_priority()
            self._update_status(f'Started session {session.id}: {session.name}')
            return session
        finally:
            self._starting_session.release()

    def _start_prepared_session(self, session_id, processing_mode, enable_live_transcription):
        row = self.db.get_session(session_id)
        if not row or row['status'] != Session.STATUS_PREPARED:
            raise ValueError('This calendar session has already started or was removed.')

        previous_session, previous_timeline = self.current_session, self.current_timeline
        session = None
        try:
            if processing_mode is not None:
                self.set_session_processing_mode(session_id, processing_mode)
            session = self.load_session(session_id, enable_live_transcription=enable_live_transcription)
            session.start()
            self.db.update_session(session_id, start_time=int(session.start_time.timestamp()))
            self.current_timeline = Timeline(session_id, session.start_time)
            self.current_session = session
            if enable_live_transcription:
                self._worker.preload()
            self.start_recording(label='main')
        except Exception:
            if session is not None:
                try:
                    session.dual_recorder.stop()
                except Exception:
                    logger.exception('Could not stop the recorder after a failed calendar start')
            self.current_session, self.current_timeline = previous_session, previous_timeline
            self._worker.forget_session(session_id)
            self.db.update_session(session_id, status=Session.STATUS_PREPARED,
                                   start_time=row['start_time'])
            self._sync_priority()
            raise
        self._sync_priority()
        self._update_status(f'Started session {session.id}: {session.name}')
        return session

    def set_source_muted(self, source: str, muted: bool) -> bool:
        """Mute or unmute 'mic' or 'system' (BU118).

        Valid before a session exists: the choice is remembered and applied to
        the recorder as soon as one is created, so the user can silence a
        source and then hit record. Returns False only for an unknown source.
        """
        if source not in self._muted_sources:
            self._update_status(f'Unknown audio source: {source}', is_error=True)
            return False

        self._muted_sources[source] = bool(muted)
        if self.current_session:
            self.current_session.set_source_muted(source, muted)
        return True

    def is_source_muted(self, source: str) -> bool:
        """True if that source is muted, session or no session."""
        return self._muted_sources.get(source, False)

    def _apply_muted_sources(self, session: Session) -> None:
        """Hand a freshly built recorder the mute state the user already chose."""
        for source, muted in self._muted_sources.items():
            if muted:
                session.set_source_muted(source, muted)

    def pause_session(self) -> bool:
        """Pause the current session.

        Pauses audio recording while keeping the session active.
        All data continues to be associated with the same session_id.

        Returns:
            True if paused successfully, False if no active session
        """
        if not self.current_session:
            self._update_status('No active session to pause', is_error=True)
            return False

        if self.current_session.status != Session.STATUS_ACTIVE:
            self._update_status(f'Session is not active (status: {self.current_session.status})', is_error=True)
            return False

        # Stop recording (suspends audio capture)
        if self.current_session.dual_recorder and self.current_session.dual_recorder.is_running:
            self.stop_recording(label='main')

        # Update session status to paused
        self.current_session.pause()
        self._sync_priority()

        self._update_status(f'Session {self.current_session.id} paused')
        return True

    def resume_session(self) -> bool:
        """Resume a paused session.

        Resumes audio recording into the same session folder.
        No new session is created.

        Returns:
            True if resumed successfully, False if no paused session
        """
        if not self.current_session:
            self._update_status('No active session to resume', is_error=True)
            return False

        if self.current_session.status != Session.STATUS_PAUSED:
            self._update_status(f'Session is not paused (status: {self.current_session.status})', is_error=True)
            return False

        # Update session status to active
        self.current_session.resume()

        # Resume recording
        if self.session_processing_mode(self.current_session.id) != PROCESSING_LIGHT:
            self._worker.preload()
        self.start_recording(label='main')
        self._sync_priority()

        self._update_status(f'Session {self.current_session.id} resumed')
        return True

    def resume_stopped_session(self, session_id: int) -> Optional[Session]:
        """Resume a previously stopped (or paused) session by its database id.

        Loads the session back in as the current session, preserving its
        original start_time, name and session_id, then continues recording
        into the same session folder. No new session row is created and
        existing transcripts/screenshots/summaries stay associated with the
        same session_id.

        Args:
            session_id: Database session ID to resume

        Returns:
            The resumed Session instance, or None if it could not be resumed
        """
        if self.current_session and self.current_session.status in (
            Session.STATUS_ACTIVE, Session.STATUS_PAUSED
        ):
            self._update_status(
                'Stop or pause the current session before resuming another', is_error=True
            )
            return None

        db_session = self.db.get_session(session_id)
        if not db_session:
            self._update_status(f'Session {session_id} not found', is_error=True)
            return None

        if db_session['status'] not in (Session.STATUS_STOPPED, Session.STATUS_PAUSED,
                                        Session.STATUS_COMPLETED, Session.STATUS_PROCESSING):
            self._update_status(
                f"Session {session_id} can't be resumed (status: {db_session['status']})", is_error=True
            )
            return None

        with self._retention_lock:
            if session_id in self._reclaiming_audio:
                self._update_status("Audio cleanup is finishing. Try resuming in a moment.", is_error=True)
                return None
            db_session = self.db.get_session(session_id)
            if not db_session:
                return None
            folder = self._get_session_path(session_id)
            staged = folder / '.audio-retention'
            audio = folder / 'audio'
            if (staged.is_dir() and not folder.is_symlink() and not staged.is_symlink()
                    and not audio.exists() and not audio.is_symlink()):
                staged.rename(audio)
            self.db.update_session(session_id, status=Session.STATUS_ACTIVE)
        try:
            session = self.load_session(session_id)
        except Exception:
            self.db.update_session(session_id, status=db_session['status'])
            raise
        self.db.update_session(session_id, audio_removed_at=None)
        if db_session.get('diarization_status', 'none') != 'none':
            # New audio: the speaker copy no longer covers the whole session.
            self._diarization.cancel(session_id)
            self.db.set_diarization(session_id, status='none')
        self.current_session = session

        if self.session_processing_mode(session_id) != PROCESSING_LIGHT:
            self._worker.preload()
        self.start_recording(label='main')
        self._sync_priority()

        self._update_status(f'Resumed session {session_id}: {session.name}')
        return session

    def stop_session(self, auto_transcribe: bool = True, background: bool = False,
                     finalize: bool = True) -> Optional[Session]:
        """Stop the current session.

        Stopping capture is quick. Everything after it - waiting for queued
        live transcriptions, transcribing chunks that have no transcript yet,
        RAG indexing, the automatic summary - is *finalization*
        (:meth:`finalize_session`). Until it completes the session stays
        flagged ``needs_finalize``, so an interrupted run is finished on the
        next start.

        Args:
            auto_transcribe: During finalization, transcribe audio chunks that
                have no transcript yet. Never re-transcribes a chunk, so it is
                cheap when live transcription kept up.
            background: Finalize on the background job thread and return
                immediately (``session_finalized_callback`` reports the end).
                Use this from a UI.
            finalize: False skips finalization for now (app shutdown).

        Returns:
            The stopped session, or None if no active session
        """
        if not self.current_session:
            self._update_status('No active session to stop', is_error=True)
            return None

        self._update_status('Stopping session...')
        # Stop recording first
        self.stop_recording(label='main')

        self.db.update_session(self.current_session.id, needs_finalize=1)
        self.current_session.stop()

        # Update timeline
        if self.current_timeline:
            self.current_timeline.set_session_end(datetime.now())

        session = self.current_session
        self.current_session = None

        if finalize and self._light_waiting(session.id):
            # Light mode: audio is kept and the session stays queued
            # (needs_finalize) until its trigger is met (BU180).
            self._update_status(f"'{session.name}' will be transcribed {self.light_trigger_phrase()}.")
            self._ensure_light_timer()
        elif finalize:
            if background:
                self._submit_finalize(session.id, auto_transcribe=auto_transcribe)
            else:
                self.finalize_session(session.id, auto_transcribe=auto_transcribe)

        self._sync_priority()
        self._release_deferred_diarization()
        self._update_status(f'Stopped session {session.id}: {session.name}')
        return session

    def finalize_session(self, session_id: int, auto_transcribe: bool = True) -> Dict[str, Any]:
        """Post-process a stopped session. Blocking: run it off the UI thread.

        Returns an outcome dict: ``transcribed`` (chunks transcribed now),
        ``indexed``, ``summarized`` and ``error``.
        """
        outcome: Dict[str, Any] = {
            'session_id': session_id, 'transcribed': 0,
            'indexed': False, 'summarized': False, 'error': None,
        }
        try:
            db_session = self.db.get_session(session_id)
            if not db_session:
                return outcome  # deleted meanwhile
            name = db_session['name']
            if self.db.is_inserted_transcript(session_id):
                return outcome  # no audio to process

            # Chunks recorded just before Stop may still be queued.
            if self._worker.pending(session_id):
                self._update_status(f"Finishing live transcription of '{name}'…")
                self._worker.wait_idle(session_id)
            self._worker.forget_session(session_id)

            mode = self.session_processing_mode(session_id)
            if mode is not None:
                outcome['processing_mode'] = mode
            if auto_transcribe and mode == PROCESSING_LIGHT:
                outcome['transcribed'] = self._transcribe_missing(
                    session_id, self._progress_reporter(session_id, name))
            elif auto_transcribe:
                outcome['transcribed'] = self._transcribe_missing(session_id)

            if not self.db.get_session(session_id):
                return outcome
            outcome['compacted'] = self._compact_after_finalize(session_id, name)
            has_transcripts = self.db.has_transcripts(session_id)
            if has_transcripts:
                self.db.update_session(session_id, transcription_status='transcribed')

            self._update_status(f"Indexing '{name}' for search…")
            outcome['indexed'] = index_session_content(self.db, session_id)

            if (SESSION.get('auto_summary_after_stop', False) and has_transcripts
                    and not self.db.get_summaries(session_id)):
                note = None
                if self._screenshot_context_enabled():  # BU235
                    note = self._describe_screenshots(session_id)
                self._update_status(f"Summarizing '{name}'…")
                try:
                    self._summarize(session_id)
                    outcome['summarized'] = True
                    if note:
                        outcome['screenshots_note'] = note
                        self._update_status(note, is_error=True)
                except Exception as e:  # noqa: BLE001 - summary is optional
                    outcome['error'] = f'Auto summary failed: {e}'
                    self._update_status(f'Auto summary failed: {e}', is_error=True)

            if self.db.get_session(session_id):
                self.db.update_session(session_id, needs_finalize=0)
        except Exception as e:  # noqa: BLE001
            outcome['error'] = str(e)
            logger.exception(f'Finalizing session {session_id} failed')
            self._update_status(f'Finishing session {session_id} failed: {e}', is_error=True)
        finally:
            self._processing_progress.pop(session_id, None)
            with self._light_lock:
                self._light_submitted.discard(session_id)
        self.queue_audio_retention()
        self._release_deferred_diarization()
        return outcome

    def audio_retention_policy(self):
        return retention.normalize(self._audio_preference(retention.PREFERENCE, retention.DEFAULT))

    def preview_audio_retention(self, policy):
        return retention.preview(self.db, policy, datetime.now(), self._get_session_path)

    def set_keep_audio(self, session_id: int, keep: bool) -> bool:
        with self._retention_lock:
            row = self.db.get_session(session_id)
            if not row or row.get('audio_removed_at'):
                return False
            self.db.update_session(session_id, keep_audio=int(keep))
        return True

    def queue_audio_retention(self):
        if self.audio_retention_policy() != retention.DEFAULT:
            self.submit_job("apply audio retention", self._apply_audio_retention)

    def _apply_audio_retention(self):
        policy = self.audio_retention_policy()
        if policy == retention.DEFAULT:
            return
        now = datetime.now()
        removed = False
        staged_for_removal = [
            row['id'] for row in self.db.list_sessions()
            if row.get('audio_removed_at') and row['status'] not in ('active', 'paused')
        ]
        candidates = retention.sessions_to_clean(self.db, policy, now)
        for row in candidates:
            session_id = row['id']
            folder = self._get_session_path(session_id)
            staged = folder / '.audio-retention'
            audio = folder / 'audio'
            try:
                if not staged.exists() and not retention.audio_ready(self.db, session_id, folder):
                    continue
                with self._retention_lock:
                    current = self.db.get_session(session_id)
                    if (not retention.eligible(current, self.audio_retention_policy(), now)
                            or current['end_time'] != row['end_time']
                            or self.is_diarizing(session_id)):
                        continue
                    if folder.is_symlink() or audio.is_symlink() or staged.is_symlink():
                        continue
                    # Detach only the audio tree while holding the lock. Slow
                    # recursive deletion runs outside it so UI actions can proceed.
                    if not staged.exists():
                        audio.rename(staged)
                    elif audio.exists():
                        continue
                    try:
                        self.db.update_session(session_id, audio_removed_at=int(now.timestamp()))
                    except Exception:
                        staged.rename(audio)
                        raise
                    staged_for_removal.append(session_id)
                    removed = True
            except Exception:
                logger.exception("Could not prepare audio removal for session %s", session_id)
                self._update_status("Could not remove session audio. Check the data folder permissions.",
                                    is_error=True)
        for session_id in staged_for_removal:
            self._reclaim_staged_audio(session_id)
        if removed and self._audio_removed_callback:
            self._audio_removed_callback()

    def _reclaim_staged_audio(self, session_id):
        folder = self._get_session_path(session_id)
        staged = folder / '.audio-retention'
        if folder.is_symlink() or staged.is_symlink() or not staged.is_dir():
            return
        with self._retention_lock:
            row = self.db.get_session(session_id)
            if (not row or not row.get('audio_removed_at')
                    or row['status'] not in ('stopped', 'completed')):
                return
            self._reclaiming_audio.add(session_id)
        try:
            shutil.rmtree(staged)
        except OSError:
            logger.exception("Could not reclaim audio space in %s", folder)
            self._update_status("Could not reclaim audio space. Check the data folder permissions.",
                                is_error=True)
        finally:
            with self._retention_lock:
                self._reclaiming_audio.discard(session_id)

    # -- audio compaction (BU172) ----------------------------------------------

    @staticmethod
    def _audio_preference(key: str, default: Any) -> Any:
        """One value from preferences.json (the settings dialog writes it)."""
        try:
            with open(paths.preferences_path(), 'r') as f:
                return json.load(f).get(key, default)
        except (OSError, ValueError, AttributeError):
            return default

    def compaction_enabled(self) -> bool:
        return bool(self._audio_preference('compress_audio_after_session', True))

    def _compaction_bitrate(self) -> int:
        return compactor.bitrate_for(self._audio_preference('audio_compression_quality',
                                                             compactor.DEFAULT_QUALITY))

    def compact_session_audio(self, session_id: int) -> 'compactor.CompactResult':
        """Merge the session's WAV chunks into one Opus file per source.
        Blocking: run it with :meth:`submit_job`. Ignores the on/off setting."""
        return compactor.compact_session(self._get_session_path(session_id), self._compaction_bitrate())

    def _compact_after_finalize(self, session_id: int, name: str) -> bool:
        """Compact when the setting is on. Never raises: the WAVs are simply
        kept (and a later "compact existing sessions" run retries)."""
        if not self.compaction_enabled() or not compactor.has_wav_chunks(self._get_session_path(session_id)):
            return False
        self._update_status(f"Compacting audio of '{name}'…")
        try:
            result = self.compact_session_audio(session_id)
        except Exception as e:  # noqa: BLE001
            logger.exception(f'Compacting audio of session {session_id} failed')
            self._update_status(f"Could not compact the audio of '{name}'; it was kept as is.", is_error=True)
            return False
        if result.errors:
            self._update_status(f"Could not compact all audio of '{name}'; it was kept as is. "
                                'Try again from Settings > Storage & Performance.', is_error=True)
        elif result.compacted:
            from ..storage.usage import format_bytes
            self._update_status(f"Audio of '{name}' compacted, {format_bytes(result.bytes_saved)} saved.")
        return result.compacted

    def compact_existing_sessions(self, progress: Optional[Callable[[int, int], None]] = None) -> Dict[str, int]:
        """Compact every finished session recorded before BU172 (or whose
        compaction failed). Blocking; ``progress(done, total)`` per session."""
        busy = {self.current_session.id} if self.current_session else set()
        todo = [s['id'] for s in self.db.list_sessions()
                if s['id'] not in busy and s.get('status') not in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED)
                and compactor.has_wav_chunks(self._get_session_path(s['id']))]
        summary = {'sessions': 0, 'failed': 0, 'bytes_saved': 0}
        for done, session_id in enumerate(todo, start=1):
            try:
                result = self.compact_session_audio(session_id)
                summary['sessions'] += 1 if result.compacted else 0
                summary['failed'] += 1 if result.errors else 0
                summary['bytes_saved'] += result.bytes_saved
            except Exception:  # noqa: BLE001
                logger.exception(f'Compacting audio of session {session_id} failed')
                summary['failed'] += 1
            if progress:
                progress(done, len(todo))
        return summary

    def finalize_in_background(self, session_id: int, auto_transcribe: bool = True) -> None:
        """Queue :meth:`finalize_session`; ``session_finalized_callback``
        receives ``(session_id, outcome)`` when it completes."""
        def done(outcome, error):
            if outcome is None:
                outcome = {'session_id': session_id, 'error': str(error)}
            if self.session_finalized_callback:
                self.session_finalized_callback(session_id, outcome)

        self._jobs.submit(
            f'finalize session {session_id}',
            lambda: self.finalize_session(session_id, auto_transcribe=auto_transcribe),
            done,
        )

    def finalize_pending_sessions(self) -> List[int]:
        """Queue finalization of sessions a previous run left unfinished.
        Light sessions still waiting for their trigger stay queued (BU180)."""
        pending = []
        for session_id in self.db.list_sessions_needing_finalize():
            if self._light_waiting(session_id):
                continue
            pending.append(session_id)
            self._submit_finalize(session_id)
        if self.light_waiting_ids():
            self._ensure_light_timer()
        return pending

    # -- processing modes (BU180) ------------------------------------------------

    def _mode_path(self, session_id: int) -> Path:
        return self._get_session_path(session_id) / _MODE_FILE

    def set_session_processing_mode(self, session_id: int, mode: str) -> None:
        """Store the mode with the session's own files (no schema change)."""
        if mode not in PROCESSING_MODES:
            raise ValueError(f'Unknown processing mode: {mode}')
        path = self._mode_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'mode': mode}))
        os.replace(tmp, path)

    def session_processing_mode(self, session_id: int) -> Optional[str]:
        """The session's mode, or None for sessions recorded before BU180."""
        try:
            mode = json.loads(self._mode_path(session_id).read_text()).get('mode')
        except (OSError, ValueError, AttributeError):
            return None
        return mode if mode in PROCESSING_MODES else None

    def light_trigger(self) -> str:
        trigger = self._audio_preference(LIGHT_TRIGGER_PREFERENCE, LIGHT_AFTER_MEETING)
        return trigger if trigger in LIGHT_TRIGGERS else LIGHT_AFTER_MEETING

    def _light_idle_seconds(self) -> float:
        try:
            minutes = int(self._audio_preference(LIGHT_IDLE_MINUTES_PREFERENCE, DEFAULT_LIGHT_IDLE_MINUTES))
        except (TypeError, ValueError):
            minutes = DEFAULT_LIGHT_IDLE_MINUTES
        return max(1, minutes) * 60.0

    def light_trigger_phrase(self) -> str:
        trigger = self.light_trigger()
        if trigger == LIGHT_PLUGGED_IN:
            return 'when the laptop is plugged in'
        if trigger == LIGHT_IDLE:
            return f'after the computer is idle for {int(self._light_idle_seconds() // 60)} min'
        return 'now'

    def _light_waiting(self, session_id: int) -> bool:
        """True for a stopped Light session whose trigger isn't met yet."""
        if self.session_processing_mode(session_id) != PROCESSING_LIGHT:
            return False
        return not self._light_trigger_met()

    def light_queue(self) -> List[int]:
        """Stopped Light sessions not transcribed yet. Survives restarts:
        they keep ``needs_finalize`` until finalization completes."""
        try:
            ids = self.db.list_sessions_needing_finalize()
        except Exception:  # noqa: BLE001
            return []
        return [sid for sid in ids if self.session_processing_mode(sid) == PROCESSING_LIGHT]

    def light_waiting_ids(self) -> set:
        """Light sessions waiting for their trigger (not yet handed to the job thread)."""
        queued = set(self.light_queue())
        with self._light_lock:
            return queued - self._light_submitted

    def sessions_in_progress(self) -> set:
        """Sessions with an after-the-meeting transcription running."""
        return set(self._processing_progress.copy())

    def is_light_queued(self, session_id: int) -> bool:
        return session_id in self.light_waiting_ids()

    def processing_progress(self, session_id: int) -> Optional[int]:
        """Percent of an after-the-meeting transcription in progress, or None."""
        return self._processing_progress.get(session_id)

    def _progress_reporter(self, session_id: int, name: str) -> Callable[[int, int], None]:
        last = {'step': -1}

        def report(done: int, total: int) -> None:
            percent = int(100 * done / total) if total else 100
            self._processing_progress[session_id] = percent
            if percent // 10 != last['step']:
                last['step'] = percent // 10
                self._update_status(f"Transcribing '{name}'… {percent}%")
        self._processing_progress[session_id] = 0
        return report

    def _light_trigger_met(self) -> bool:
        trigger = self.light_trigger()
        if trigger == LIGHT_AFTER_MEETING:
            return True
        live = self.current_session
        if live is not None and live.status in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED):
            return False  # never compete with a recording
        if trigger == LIGHT_PLUGGED_IN:
            try:
                return self.on_battery_probe() is not True  # unknown = a desktop on mains
            except Exception:  # noqa: BLE001
                return True
        try:
            idle = self.idle_seconds_probe()
        except Exception:  # noqa: BLE001
            idle = None
        if idle is not None:
            return idle >= self._light_idle_seconds()
        try:
            quiet = self.quiet_probe()
        except Exception:  # noqa: BLE001
            quiet = None
        if quiet is None:
            return True  # no way to tell: never hold the transcript back forever
        if not quiet:
            self._quiet_since = None
            return False
        now = time.monotonic()
        if self._quiet_since is None:
            self._quiet_since = now
        return now - self._quiet_since >= self._light_idle_seconds()

    def check_light_queue(self) -> List[int]:
        """Hand queued Light sessions to the job thread once their trigger is
        met. Cheap: the light timer calls it once a minute."""
        queued = sorted(self.light_waiting_ids())
        if not queued or not self._light_trigger_met():
            return []
        for session_id in queued:
            self._submit_finalize(session_id)
        return queued

    def _submit_finalize(self, session_id: int, auto_transcribe: bool = True) -> None:
        if self.session_processing_mode(session_id) == PROCESSING_LIGHT:
            with self._light_lock:
                self._light_submitted.add(session_id)
        self.finalize_in_background(session_id, auto_transcribe=auto_transcribe)

    def _ensure_light_timer(self) -> None:
        """A daemon thread that wakes once a minute while Light sessions wait."""
        with self._light_lock:
            if self._light_thread is not None and self._light_thread.is_alive():
                return
            self._light_stop.clear()
            self._light_thread = threading.Thread(target=self._light_loop, name='light-queue', daemon=True)
            self._light_thread.start()

    def _light_loop(self) -> None:
        try:
            while not self._light_stop.wait(LIGHT_CHECK_SECONDS):
                try:
                    self.check_light_queue()
                    if not self.light_waiting_ids():
                        return
                except Exception:  # noqa: BLE001 - keep checking
                    logger.exception('Checking the Light transcription queue failed')
        finally:
            self.db.release_thread_connection()

    def submit_job(self, label: str, fn: Callable[[], Any],
                   on_done: Optional[JobCallback] = None) -> None:
        """Run ``fn`` on the background job thread (after queued jobs);
        ``on_done(result, error)`` is called on that thread."""
        self._jobs.submit(label, fn, on_done)

    def _transcribe_missing(self, session_id: int,
                            progress: Optional[Callable[[int, int], None]] = None) -> int:
        """Batch-transcribe the session's chunks that have no transcript yet."""
        processor = self.transcription_processor_factory(
            str(self._get_session_path(session_id)), db=self.db
        )
        results = (processor.process_all(session_id, progress=progress) if progress
                   else processor.process_all(session_id))
        return len(results.get('microphone', [])) + len(results.get('system', []))

    def session_has_audio(self, session_id: int) -> bool:
        return session_audio.has_audio(self._get_session_path(session_id))

    def transcribe_session(self, session_id: int,
                           progress: Optional[Callable[[int, int], None]] = None) -> Dict[str, Any]:
        """Transcribe a stored session's untranscribed audio and index it.
        Blocking: run it with :meth:`submit_job`. ``progress(done, total)``
        is called on that job thread as chunks finish."""
        db_session = self.db.get_session(session_id)
        if not db_session:
            raise ValueError(f'Session {session_id} not found')
        if self.db.is_inserted_transcript(session_id):
            return {'session_id': session_id, 'transcribed': 0, 'has_transcripts': True}
        if not self.session_has_audio(session_id):
            raise ValueError(session_audio.AUDIO_REMOVED)
        self._update_status(f"Transcribing '{db_session['name']}'…")
        count = self._transcribe_missing(session_id, progress)
        if self.db.has_transcripts(session_id):
            self.db.update_session(session_id, transcription_status='transcribed')
            index_session_content(self.db, session_id)
            self.queue_audio_retention()
        return {'session_id': session_id, 'transcribed': count,
                'has_transcripts': self.db.has_transcripts(session_id)}

    def summarize_session(self, session_id: int) -> Dict[str, Any]:
        """Generate and store a summary, then re-index. Blocking: run it with
        :meth:`submit_job`. Raises when the session has no transcript text."""
        db_session = self.db.get_session(session_id)
        if not db_session:
            raise ValueError(f'Session {session_id} not found')
        self._update_status(f"Summarizing '{db_session['name']}'…")
        return self._summarize(session_id)

    # -- screenshot context before the summary (BU235) ---------------------------

    def _screenshot_context_enabled(self) -> bool:
        """Settings → Summary → Describe screenshots before the summary."""
        from ..screenshots.context_generator import DESCRIBE_BEFORE_SUMMARY, describe_before_summary
        return describe_before_summary(self._audio_preference(DESCRIBE_BEFORE_SUMMARY, None))

    def _describe_screenshots(self, session_id: int) -> Optional[str]:
        """Describe the session's screenshots that have no AI context yet.
        Returns a one-line note when some could not be described."""
        from ..screenshots.context_generator import describe_missing_screenshots
        try:
            return describe_missing_screenshots(
                self.db, session_id,
                progress=lambda done, total: self._update_status(f"Describing screenshots {done}/{total}…"))
        except Exception as e:  # noqa: BLE001 - the summary is made without them
            logger.warning(f'Describing screenshots of session {session_id} failed: {e}')
            return "Screenshots could not be described; the summary uses the transcript only."

    def _summarize(self, session_id: int) -> Dict[str, Any]:
        transcripts = self.db.get_transcripts(session_id)
        full_transcript = ' '.join(t.get('text', '') for t in transcripts if t.get('text'))
        if not full_transcript.strip():
            raise ValueError('No transcript text to summarize')
        summary = SummaryGenerator(db=self.db).generate_and_store(
            transcript=full_transcript,
            session_id=session_id,
            summary_type='full'
        )
        self.db.update_session(session_id, summary_status='summarized')
        try:
            index_session_content(self.db, session_id)
        except Exception as e:  # noqa: BLE001
            self._update_status(f'RAG indexing failed for session {session_id}: {str(e)}', is_error=True)
        from ..summarization.action_items import extract_after_summary  # BU198
        extract_after_summary(self.db, session_id)
        return summary

    # -- diarization (BU165) ---------------------------------------------------

    def diarization_refusal(self, session_id: int) -> Optional[str]:
        """Why the session can't be diarized now, or None when it can."""
        db_session = self.db.get_session(session_id)
        if not db_session:
            return 'Session not found'
        live = self.current_session
        if db_session['status'] in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED) or (
                live is not None and live.id == session_id
                and live.status in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED)):
            return 'Stop recording first'
        if self.db.is_inserted_transcript(session_id):
            return 'An inserted transcript has no audio'
        if not self.session_has_audio(session_id):
            return session_audio.AUDIO_REMOVED
        if db_session.get('transcription_status') != 'transcribed' or not self.db.has_transcripts(session_id):
            return 'Transcribe the session first'
        return None

    def start_diarization(self, session_id: int) -> bool:
        """Queue a full diarization run (also when one already succeeded).

        Returns False when the session is already queued or running.

        Raises:
            ValueError: the session can't be diarized (message for the user).
        """
        with self._retention_lock:
            if self._recording_live():
                # BU182: speaker detection never competes with a meeting; it is
                # queued and starts once recording has stopped.
                row = self.db.get_session(session_id)
                if not row:
                    raise ValueError('Session not found')
                if self.db.is_inserted_transcript(session_id):
                    raise ValueError('An inserted transcript has no audio')
                if session_id in self._deferred_diarization or self._diarization.is_active(session_id):
                    return False
                self._deferred_diarization.add(session_id)
                self._update_status(f"Speaker detection for '{row['name']}' will start after recording stops.")
                return True
            refusal = self.diarization_refusal(session_id)
            if refusal:
                raise ValueError(refusal)
            return self._diarization.submit(session_id)

    def _recording_live(self) -> bool:
        session = self.current_session
        return session is not None and session.status in (Session.STATUS_ACTIVE, Session.STATUS_PAUSED)

    def _release_deferred_diarization(self) -> None:
        """Start queued diarizations once nothing records. A session that is
        still waiting for its own finalization releases itself afterwards."""
        if self._recording_live() or not self._deferred_diarization:
            return
        for session_id in sorted(self._deferred_diarization):
            row = self.db.get_session(session_id)
            if row and row.get('needs_finalize'):
                continue
            self._deferred_diarization.discard(session_id)
            if not row:
                continue
            try:
                self.start_diarization(session_id)
            except ValueError as e:
                self._update_status(f"Speaker detection for '{row['name']}' did not start: {e}", is_error=True)

    def cancel_diarization(self, session_id: int) -> bool:
        """Stop a queued or running diarization; the session is left as it was."""
        if session_id in self._deferred_diarization:
            self._deferred_diarization.discard(session_id)
            return True
        return self._diarization.cancel(session_id)

    def is_diarizing(self, session_id: int) -> bool:
        return session_id in self._deferred_diarization or self._diarization.is_active(session_id)

    def diarization_error(self, session_id: int) -> Optional[str]:
        """The last failed run's error, while this app runs."""
        return self._diarization.last_error(session_id)

    def enable_diarization(self, session_id: int) -> bool:
        """Show the speaker transcript. True when it switched at once (status
        'ready'); False when a run had to be queued (see start_diarization)."""
        db_session = self.db.get_session(session_id)
        if db_session and db_session.get('diarization_status') == 'ready':
            self.db.set_diarization(session_id, enabled=True)
            self._reindex_in_background(session_id)
            return True
        self.start_diarization(session_id)
        return False

    def disable_diarization(self, session_id: int) -> None:
        """Back to the original transcript. The speaker rows are kept, so
        enabling again is instant."""
        self.db.set_diarization(session_id, enabled=False)
        self._reindex_in_background(session_id)

    def _reindex_in_background(self, session_id: int) -> None:
        self._jobs.submit(f're-index session {session_id}',
                          lambda: index_session_content(self.db, session_id))

    def _auto_generate_summary(self, session: Session) -> None:
        """Automatically generate a summary for a session if conditions are met.

        Args:
            session: The session to generate a summary for
        """
        session_id = session.id
        if self.db.get_summaries(session_id):
            self._update_status(f'Summary already exists for session {session_id}, skipping auto-summary')
            return
        if not self.db.has_transcripts(session_id):
            self._update_status(f'No transcripts found for session {session_id}, cannot auto-summarize')
            return
        self._update_status(f'Auto-generating summary for session {session_id}...')
        self._summarize(session_id)
        self._update_status(f'Auto-summary completed for session {session_id}')

    def get_active_session(self) -> Optional[Session]:
        """Get the currently active session.

        Returns:
            Active session or None
        """
        return self.current_session

    def set_active_session(self, session: Session) -> None:
        """Set the active session.

        Args:
            session: Session to make active
        """
        self.current_session = session

        # Create timeline if not exists
        if not self.current_timeline:
            start_time = session.start_time or datetime.now()
            self.current_timeline = Timeline(session.id, start_time)

    def start_recording(self, label: str = 'recording') -> str:
        """Start recording audio in the current session.

        Args:
            label: Recording label

        Returns:
            Path to audio directory
        """
        if not self.current_session:
            raise RuntimeError('No active session')

        # Track in timeline
        if self.current_timeline:
            self.current_timeline.add_audio_start(label)

        self._update_status('Recording started...')
        return self.current_session.start_recording(label)

    def stop_recording(self, label: str = 'recording') -> Optional[str]:
        """Stop recording audio in the current session.

        Args:
            label: Recording label

        Returns:
            Path to saved audio file
        """
        if not self.current_session:
            return None

        self._update_status('Recording stopped.')

        output_path = self.current_session.stop_recording(label)

        # Track in timeline
        if self.current_timeline and output_path:
            self.current_timeline.add_audio_end(output_path, label)

        return output_path

    def capture_screenshot(self, label: str = 'screenshot') -> str:
        """Capture a screenshot in the current session.

        Args:
            label: Screenshot label

        Returns:
            Path to saved screenshot
        """
        if not self.current_session:
            raise RuntimeError('No active session')

        output_path = self.current_session.capture_screenshot(label)

        # Track in timeline
        if self.current_timeline:
            self.current_timeline.add_screenshot(output_path, label)

        return output_path

    def import_clipboard_screenshot(self, image) -> str:
        """Save an image taken from the clipboard (e.g. a Win+Shift+S snip)
        as a screenshot of the current session (BU110).

        Returns:
            Path to saved screenshot
        """
        if not self.current_session:
            raise RuntimeError('No active session')

        output_path = self.current_session.screenshot_capture.import_image(
            image,
            session_name=self.current_session.name,
            session_id=self.current_session.id
        )

        if self.current_timeline:
            self.current_timeline.add_screenshot(output_path, 'clipboard')

        return output_path

    def capture_interactive_region(self, label: str = 'region') -> Optional[str]:
        """Capture an interactive region screenshot in the current session.

        Args:
            label: Screenshot label

        Returns:
            Path to saved screenshot, or None if cancelled
        """
        if not self.current_session:
            raise RuntimeError('No active session')

        # Obtener el nombre de la sesión para el nombre del archivo
        session_name = self.current_session.name

        output_path = self.current_session.screenshot_capture.capture_interactive_region(
            session_name=session_name,
            session_id=self.current_session.id
        )

        # Track in timeline
        if output_path and self.current_timeline:
            self.current_timeline.add_screenshot(output_path, label)

        return output_path

    def process_transcriptions(self, session=None) -> Dict[str, List[Dict[str, Any]]]:
        """Process transcriptions for a session (blocking).

        Transcribes only chunks that have no transcript yet, then updates the
        transcription status and RAG index.

        Args:
            session: Session to process transcriptions for. If None, uses current_session.

        Returns:
            Dictionary with transcription results
        """
        if not session:
            session = self.current_session

        if not session:
            raise RuntimeError('No active session')

        result = session.process_transcriptions()

        # Update transcription status in database
        # Check if there are any transcripts in the database (from live transcription or batch processing)
        if self.db.has_transcripts(session.id):
            self.db.update_session(session.id, transcription_status='transcribed')
            self._update_status(f'Transcription completed for session {session.id}')

            # Index the session content for RAG search
            try:
                index_session_content(self.db, session.id)
                self._update_status(f'RAG indexing completed for session {session.id}')
            except Exception as e:
                self._update_status(f'RAG indexing failed for session {session.id}: {str(e)}', is_error=True)

        return result

    def get_timeline(self) -> Optional[Timeline]:
        """Get the current timeline.

        Returns:
            Current timeline or None
        """
        return self.current_timeline

    def list_sessions(self) -> List[Dict[str, Any]]:
        """List all sessions from database.

        Returns:
            List of session dictionaries
        """
        return self.db.list_sessions()

    def get_session_summary(self, session_id: int) -> Optional[Dict[str, Any]]:
        """Get summary for a session.

        Args:
            session_id: Database session ID

        Returns:
            Session summary or None if not found
        """
        try:
            session = self.load_session(session_id, with_capture=False)
            return session.get_summary()
        except Exception as e:
            self._update_status(f'Failed to get session summary: {str(e)}', is_error=True)
            return None

    def close(self) -> None:
        """Clean up resources.

        A session still recording or paused is stopped without finalizing
        (it stays flagged and is finalized on the next start), so closing
        never waits for indexing or the summary request.
        """
        if self.current_session and self.current_session.status in (
            Session.STATUS_ACTIVE, Session.STATUS_PAUSED
        ):
            try:
                self.stop_session(auto_transcribe=False, finalize=False)
            except Exception as e:  # noqa: BLE001
                logger.error(f'Failed to stop session on close: {e}')

        self._light_stop.set()  # queued Light sessions resume on the next start
        if self._light_thread is not None:
            self._light_thread.join(timeout=1.0)
        # Let the last queued chunks finish; leftovers are handled next start.
        self._worker.stop(drain_timeout=CLOSE_DRAIN_SECONDS)
        # A diarization stops between segments; one that doesn't in time is
        # left 'running' and marked failed on the next start.
        self._diarization.cancel_all()
        diarization_done = self._diarization.wait(timeout=CLOSE_DRAIN_SECONDS)

        # A background job (Stop's background finalize, or a Transcribe /
        # Summarize / Upload Audio submitted from the UI) may still be
        # mid-query on its own DB connection; disconnecting under it raised
        # "'NoneType' object has no attribute 'cursor'" in that thread. Give
        # it the same bounded grace period, and only disconnect once it's
        # actually done - a job still running past that keeps the database
        # open, which is safe (its daemon thread and connection are reclaimed
        # by the OS at process exit) and rare (the drain above already lets
        # queued transcription finish first).
        if not self._jobs.wait(timeout=CLOSE_DRAIN_SECONDS) or not diarization_done:
            logger.warning(
                'A background job is still running at close() - leaving the database connected'
            )
        elif self.db:
            self.db.disconnect()

        self._update_status('SessionManager closed')

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
