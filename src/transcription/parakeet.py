"""Parakeet ASR engine integration using ONNX Runtime via onnx-asr.

This module intentionally avoids importing torch, openai-whisper or
faster-whisper. It is CPU-first; when the optional GPU build of ONNX Runtime is
installed (requirements-gpu.txt) and the "Use graphics card" setting allows it,
the model runs on the graphics card and falls back to the CPU if that fails
(BU183).
"""

from __future__ import annotations

import difflib
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import soundfile as sf

try:
    from ..config import TRANSCRIPTION as _TRANSCRIPTION
except Exception:  # pragma: no cover - config should always import
    _TRANSCRIPTION = {}

logger = logging.getLogger(__name__)

# onnx-asr accepts these input rates directly (it resamples internally).
_SUPPORTED_SAMPLE_RATES = (8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000)


class ParakeetError(Exception):
    """Base exception for Parakeet transcription errors."""


class ModelLoadError(ParakeetError):
    """Failed to load Parakeet model."""


class TranscriptionError(ParakeetError):
    """Failed to transcribe audio."""


class ParakeetEngine:
    """Wrapper for NVIDIA Parakeet TDT v3 through the onnx-asr package.

    The default model name follows onnx-asr's public quickstart:
    ``nemo-parakeet-tdt-0.6b-v3``. It loads only from the files installed by
    ``src/model_manager.py`` for the configured quantization - never a download
    at runtime (BU123).

    Parakeet does not support Whisper-style ``initial_prompt``. The method
    accepts that parameter only to remain compatible with the existing
    TranscriptionProcessor interface; deduplication/context remains handled by
    the processor.

    ``load()`` and inference are thread-safe: concurrent first calls load the
    model once, and inferences run one at a time (in parallel they would only
    fight over the same CPU cores). Use :func:`get_shared_engine` so the whole
    app holds a single copy of the model.
    """

    DEFAULT_MODEL = "nemo-parakeet-tdt-0.6b-v3"
    DEFAULT_LANGUAGE = "auto"
    _UNSET = object()

    def __init__(
        self,
        model_path: Optional[str] = None,
        scorer_path: Optional[str] = None,
        language: str = DEFAULT_LANGUAGE,
        intra_threads: Optional[int] = None,
        inter_threads: int = 1,
        quantization: Any = _UNSET,
        use_gpu: str = "auto",
    ):
        """Initialize Parakeet engine.

        Args:
            model_path: onnx-asr model name or local model directory. Defaults
                to ``config.TRANSCRIPTION['model']``.
            scorer_path: Kept for API compatibility; unused.
            language: Kept for API compatibility. Parakeet v3 can auto-detect
                supported languages.
            intra_threads: ONNX Runtime intra-op thread count. Defaults to
                ``config.TRANSCRIPTION['intra_threads']``, else up to 4.
            inter_threads: ONNX Runtime inter-op thread count.
            quantization: onnx-asr weight quantization (``"int8"``) or None for
                full precision. Defaults to ``config.TRANSCRIPTION['quantization']``.
            use_gpu: "auto" runs on a supported graphics card when the GPU
                build of ONNX Runtime is installed; "off" always uses the CPU.
        """
        self.model_path = model_path or _TRANSCRIPTION.get("model") or self.DEFAULT_MODEL
        self.scorer_path = scorer_path
        self.language = language or self.DEFAULT_LANGUAGE
        self.intra_threads = (
            intra_threads
            or _TRANSCRIPTION.get("intra_threads")
            or max(1, min(os.cpu_count() or 1, 4))
        )
        self.inter_threads = max(1, inter_threads)
        self.quantization = (
            _TRANSCRIPTION.get("quantization") if quantization is self._UNSET else quantization
        )

        self._model: Any = None
        self._loaded = False
        self._model_type = "parakeet-onnx"
        self._model_name: Optional[str] = None
        self._loaded_quantization: Optional[str] = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._last_used = time.monotonic()
        self._pending: Dict[str, Any] = {}
        self.use_gpu = use_gpu
        self.device = "cpu"  # where the loaded model actually runs
        # Called once with a plain-language message when the graphics card
        # could not be used and the CPU took over.
        self.on_notice: Optional[Callable[[str], None]] = None
        self._gpu_failure_reported = False

    def configure(self, intra_threads: Any = _UNSET, quantization: Any = _UNSET,
                  use_gpu: Any = _UNSET) -> bool:
        """Change threads / precision (BU182). Applied at the next model load,
        never mid-inference. Returns True when a loaded model is now stale and
        should be unloaded once nothing is using it."""
        with self._load_lock:
            if intra_threads is not self._UNSET:
                wanted = (intra_threads or _TRANSCRIPTION.get("intra_threads")
                          or max(1, min(os.cpu_count() or 1, 4)))
                if wanted != self.intra_threads:
                    self._pending["intra_threads"] = intra_threads
            if quantization is not self._UNSET and quantization != self._loaded_quantization:
                self._pending["quantization"] = quantization
            if use_gpu is not self._UNSET:
                if use_gpu != self.use_gpu:
                    self._pending["use_gpu"] = use_gpu
                else:
                    self._pending.pop("use_gpu", None)
            if not self._loaded:
                self._apply_pending()
                return False
            if quantization is not self._UNSET and quantization == self._loaded_quantization:
                self._pending.pop("quantization", None)
            return bool(self._pending)

    def _apply_pending(self) -> None:
        pending, self._pending = self._pending, {}
        if "intra_threads" in pending:
            self.intra_threads = (pending["intra_threads"]
                                  or _TRANSCRIPTION.get("intra_threads")
                                  or max(1, min(os.cpu_count() or 1, 4)))
        if "quantization" in pending:
            self.quantization = pending["quantization"]
        if "use_gpu" in pending:
            self.use_gpu = pending["use_gpu"]

    def _fall_back_to_installed_precision(self) -> None:
        """Compact (int8) needs its own files; without them use full precision
        when that is installed. Never downloads."""
        if not self.quantization or os.path.isdir(self.model_path):
            return
        try:
            from .. import model_manager

            wanted = next(m for m in model_manager.required_models(self.quantization)
                          if m.name == model_manager.PARAKEET)
            if model_manager.is_installed(models=[wanted]):
                return
            full = next(m for m in model_manager.required_models(None)
                        if m.name == model_manager.PARAKEET)
            if model_manager.is_installed(models=[full]):
                logger.warning("Compact Parakeet files are missing; using full precision")
                self.quantization = None
        except Exception as exc:  # noqa: BLE001 - the normal load reports the real problem
            logger.debug("Precision fallback check skipped: %s", exc)

    def idle_seconds(self) -> float:
        """Seconds since the model was last loaded or used."""
        return time.monotonic() - self._last_used

    def load(self) -> None:
        """Load Parakeet model through onnx-asr.

        Raises:
            ModelLoadError: If onnx-asr is missing or the model cannot be loaded.
        """
        if self._loaded:
            return
        with self._load_lock:
            if self._loaded:
                return
            self._load()

    def _load(self) -> None:
        self._apply_pending()
        self._fall_back_to_installed_precision()
        try:
            # Import lazily so the app can start even if the dependency is missing.
            import onnx_asr
        except ImportError as exc:
            raise ModelLoadError(
                "Failed to import onnx-asr. Install it with: "
                "pip install \"onnx-asr[cpu,hub]\""
            ) from exc

        try:
            start = time.perf_counter()
            self._model = self._load_onnx_asr_model(onnx_asr)
            self._model_name = self.model_path
            self._loaded = True
            self._last_used = time.monotonic()
            logger.info(
                "Loaded Parakeet model '%s' (%s) on %s using onnx-asr in %.2fs "
                "(intra_threads=%s, inter_threads=%s)",
                self.model_path,
                self._loaded_quantization or "full precision",
                self.device,
                time.perf_counter() - start,
                self.intra_threads,
                self.inter_threads,
            )
        except Exception as exc:
            raise ModelLoadError(
                f"Failed to load Parakeet model '{self.model_path}': {exc}"
            ) from exc

    def _session_options(self) -> Any:
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = self.intra_threads
        options.inter_op_num_threads = self.inter_threads
        # The arena keeps every allocation's high-water mark for the life of
        # the model (and over-allocates in powers of two); without it, memory
        # between inferences goes back to the OS.
        options.enable_cpu_mem_arena = False
        # Errors only: the GPU build otherwise prints harmless graph-placement
        # warnings on every load.
        options.log_severity_level = 3
        return options

    def _model_dir(self) -> str:
        """Local folder holding exactly the files for ``self.quantization``.

        ``model_path`` may itself be a model directory; otherwise it must be
        the model the model manager installs.
        """
        if os.path.isdir(self.model_path):
            return self.model_path
        from .. import model_manager

        if self.model_path != self.DEFAULT_MODEL:
            raise ModelLoadError(
                f"'{self.model_path}' is not a model directory, and only "
                f"'{self.DEFAULT_MODEL}' is installed by setup."
            )
        parakeet = next(
            m for m in model_manager.required_models(self.quantization)
            if m.name == model_manager.PARAKEET
        )
        if not model_manager.is_installed(models=[parakeet]):
            raise ModelLoadError(
                f"The speech-to-text model (Parakeet, "
                f"{self.quantization or 'full precision'}) is not installed. "
                f"{model_manager.SETUP_HINT}"
            )
        return str(model_manager.snapshot_dir(parakeet))

    def _load_onnx_asr_model(self, onnx_asr: Any) -> Any:
        """Load the configured quantization, with our thread counts, from disk.

        There is no fallback to another variant: that would mean a multi-GB
        download in the middle of a session.
        """
        model_dir = self._model_dir()
        try:
            options = self._session_options()
        except Exception as exc:  # noqa: BLE001 - thread tuning is optional
            logger.warning("Could not build ONNX Runtime session options: %s", exc)
            options = None

        kwargs: Dict[str, Any] = {"quantization": self.quantization}
        if options is not None:
            kwargs["sess_options"] = options
        providers = choose_providers(self.use_gpu)
        model = None
        if providers[0] != CPU_PROVIDER:
            try:
                _preload_gpu_libraries(providers[0])
                # An existing local directory makes onnx-asr resolve files offline.
                model = onnx_asr.load_model(self.DEFAULT_MODEL, model_dir,
                                            providers=providers, **kwargs)
                started = _model_providers(model)
                if started and providers[0] not in started:
                    raise RuntimeError(f"{providers[0]} did not start")
                self.device = "gpu"
            except Exception as exc:  # noqa: BLE001 - the CPU always works
                model = None
                self._report_gpu_failure(exc)
        if model is None:
            model = onnx_asr.load_model(self.DEFAULT_MODEL, model_dir,
                                        providers=[CPU_PROVIDER], **kwargs)
            self.device = "cpu"
        self._loaded_quantization = self.quantization
        return model

    def _report_gpu_failure(self, exc: Exception) -> None:
        logger.warning("Graphics card unavailable for transcription, using the CPU: %s", exc)
        if self._gpu_failure_reported:
            return
        self._gpu_failure_reported = True
        if self.on_notice:
            try:
                self.on_notice("The graphics card could not be used for transcription, "
                               "so Chronicle is using the processor instead.")
            except Exception as cb_exc:  # noqa: BLE001
                logger.debug("GPU notice callback raised: %s", cb_exc)

    def is_loaded(self) -> bool:
        """Check if model is loaded."""
        return self._loaded

    def transcribe(self, audio_path: str, initial_prompt: Optional[str] = None) -> str:
        """Transcribe an audio file to text.

        Args:
            audio_path: Path to a WAV (or other soundfile-readable) file.
            initial_prompt: Ignored. Kept for compatibility with previous
                Whisper-based processor calls.

        Returns:
            Transcribed text string.

        Raises:
            TranscriptionError: If transcription fails.
            ModelLoadError: If model cannot be loaded.
        """
        audio_path = str(audio_path)
        try:
            samples, sample_rate = sf.read(audio_path, dtype="float32", always_2d=False)
        except Exception as exc:
            raise TranscriptionError(f"Could not read audio file {audio_path}: {exc}") from exc
        return self.transcribe_array(samples, sample_rate, label=audio_path)

    def transcribe_array(
        self, samples: np.ndarray, sample_rate: int, label: str = "<array>"
    ) -> str:
        """Transcribe in-memory audio (mono or multichannel, any supported rate)."""
        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        if sample_rate not in _SUPPORTED_SAMPLE_RATES:
            raise TranscriptionError(f"Unsupported sample rate {sample_rate} Hz for {label}")

        # Lock order everywhere: _infer_lock, then _load_lock (see unload()).
        with self._infer_lock:
            if self._model is None:
                self.load()  # raises ModelLoadError
            model = self._model
            try:
                start = time.perf_counter()
                result = model.recognize(samples, sample_rate=sample_rate)
                self._last_used = time.monotonic()
            except Exception as exc:
                raise TranscriptionError(f"Parakeet transcription failed: {exc}") from exc
        try:
            text = self._extract_text(result)
            logger.info(
                "Parakeet transcription for %s took %.2fs model='%s'",
                label,
                time.perf_counter() - start,
                self.model_path,
            )
            return text
        except Exception as exc:
            raise TranscriptionError(f"Parakeet transcription failed: {exc}") from exc

    def transcribe_stream(self, audio_chunk: Any, initial_prompt: Optional[str] = None) -> str:
        """Transcribe an in-memory 16 kHz mono chunk (kept for older call sites)."""
        return self.transcribe_array(audio_chunk, 16000, label="<stream>")

    @staticmethod
    def _extract_text(result: Any) -> str:
        """Extract text from possible onnx-asr result shapes."""
        if result is None:
            return ""

        if isinstance(result, str):
            return result.strip()

        # Common typed result objects may expose .text or .transcript.
        for attr in ("text", "transcript", "sentence"):
            value = getattr(result, attr, None)
            if isinstance(value, str):
                return value.strip()

        if isinstance(result, dict):
            for key in ("text", "transcript", "sentence"):
                value = result.get(key)
                if isinstance(value, str):
                    return value.strip()
            # Some APIs return segments/tokens; join recognizable text fields.
            for key in ("segments", "tokens", "results"):
                value = result.get(key)
                if isinstance(value, list):
                    parts = []
                    for item in value:
                        if isinstance(item, str):
                            parts.append(item)
                        elif isinstance(item, dict):
                            item_text = item.get("text") or item.get("token")
                            if isinstance(item_text, str):
                                parts.append(item_text)
                        else:
                            item_text = getattr(item, "text", None)
                            if isinstance(item_text, str):
                                parts.append(item_text)
                    if parts:
                        return " ".join(parts).strip()

        if isinstance(result, (list, tuple)):
            parts = []
            for item in result:
                text = ParakeetEngine._extract_text(item)
                if text:
                    parts.append(text)
            if parts:
                return " ".join(parts).strip()

        return str(result).strip()

    def get_model_info(self) -> Dict[str, Any]:
        """Get information about the loaded model."""
        return {
            "loaded": self._loaded,
            "model_path": self.model_path,
            "model_name": self._model_name,
            "scorer_path": self.scorer_path,
            "model_type": self._model_type,
            "language": self.language,
            "device": self.device if self._loaded else None,
            "runtime": "onnx-asr",
            "quantization": self._loaded_quantization if self._loaded else self.quantization,
            "intra_threads": self.intra_threads,
            "inter_threads": self.inter_threads,
            "sample_rate": 16000,
        }

    def unload(self) -> None:
        """Unload model to free memory (waits for a running inference)."""
        with self._infer_lock, self._load_lock:
            if self._model is None:
                return
            self._model = None
            self._loaded = False
        logger.info("Parakeet model unloaded")


# -- low-resource tuning (BU182) -------------------------------------------------

INT8_MIN_AGREEMENT = 0.97  # compact Parakeet is used only when it agrees this much with full precision
IDLE_UNLOAD_MINUTES = {"1": 60, "5": 300, "15": 900, "never": None}


def resolve_threads(value: Any, cores: Optional[int] = None) -> Optional[int]:
    """The "CPU threads" setting as an ONNX thread count; None means Auto."""
    try:
        count = int(value)
    except (TypeError, ValueError):
        return None
    return max(1, min(count, cores or os.cpu_count() or count))


def resolve_idle_seconds(value: Any, default: Optional[int] = 300) -> Optional[int]:
    """The "unload after idle" setting in seconds; None keeps the model loaded."""
    return IDLE_UNLOAD_MINUTES.get(str(value), default)


def _words(text: str) -> list:
    return re.findall(r"[\w']+", (text or "").lower())


def word_agreement(reference: str, candidate: str) -> float:
    """Share of words two transcripts have in common, in order (0-1)."""
    a, b = _words(reference), _words(candidate)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    matched = sum(block.size for block in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return matched / max(len(a), len(b))


def int8_passes(agreement: Optional[float]) -> bool:
    return agreement is not None and agreement >= INT8_MIN_AGREEMENT


def check_compact_precision(sample_path: str, engine_factory=None) -> Dict[str, Any]:
    """Transcribe the sample with both precisions; compact is OK only when its
    words agree with full precision at least :data:`INT8_MIN_AGREEMENT`.

    Never raises: a missing sample, model or int8 CPU fault is ``ok: False``.
    """
    engine_factory = engine_factory or (lambda quantization: ParakeetEngine(quantization=quantization))
    result: Dict[str, Any] = {"ok": False, "agreement": None, "checked_at": int(time.time())}
    engines = []
    try:
        if not sample_path or not os.path.isfile(sample_path):
            result["reason"] = "no sample"
            return result
        texts = []
        for quantization in (None, "int8"):
            engine = engine_factory(quantization)
            engines.append(engine)
            texts.append(engine.transcribe(sample_path))
        result["agreement"] = round(word_agreement(texts[0], texts[1]), 4)
        result["ok"] = bool(texts[0].strip()) and int8_passes(result["agreement"])
    except Exception as exc:  # noqa: BLE001 - unsupported CPU, missing model, bad audio
        logger.info("Compact precision check failed: %s", exc)
        result["reason"] = str(exc)
    finally:
        for engine in engines:
            try:
                engine.unload()
            except Exception:  # noqa: BLE001
                pass
    return result


def resolve_quantization(setting: Any, check: Optional[Dict[str, Any]], avx_vnni: Optional[bool]) -> Optional[str]:
    """"int8" only when the setting is Auto, the CPU has AVX-VNNI and the
    accuracy check passed on this machine; otherwise full precision."""
    if setting != "auto" or not avx_vnni or not check:
        return None
    return "int8" if check.get("ok") and int8_passes(check.get("agreement")) else None


# -- graphics card (BU183) --------------------------------------------------------

CPU_PROVIDER = "CPUExecutionProvider"
# Tried in this order. TensorRT is left out on purpose: it compiles engines for
# minutes on first use and needs its own libraries.
GPU_PROVIDERS = ("CUDAExecutionProvider", "ROCMExecutionProvider", "DmlExecutionProvider")
GPU_LABELS = {"CUDAExecutionProvider": "CUDA", "ROCMExecutionProvider": "ROCm",
              "DmlExecutionProvider": "DirectML"}


def available_providers() -> List[str]:
    try:
        import onnxruntime as ort

        return list(ort.get_available_providers())
    except Exception:  # noqa: BLE001 - no runtime means no GPU
        return [CPU_PROVIDER]


def gpu_provider(available: Optional[List[str]] = None) -> Optional[str]:
    """The graphics-card provider the installed ONNX Runtime offers, if any."""
    available = available_providers() if available is None else available
    return next((p for p in GPU_PROVIDERS if p in available), None)


def choose_providers(setting: Any, available: Optional[List[str]] = None) -> List[str]:
    """Execution providers for the "Use graphics card" setting (Auto / Off)."""
    if setting != "off":
        gpu = gpu_provider(available)
        if gpu:
            return [gpu, CPU_PROVIDER]
    return [CPU_PROVIDER]


def _preload_gpu_libraries(provider: str) -> None:
    """Load the CUDA/cuDNN libraries installed as pip packages, if present."""
    if provider != "CUDAExecutionProvider":
        return
    import onnxruntime as ort

    preload = getattr(ort, "preload_dlls", None)
    if preload:
        preload()


def _model_providers(model: Any) -> List[str]:
    """Providers of the speech model's ONNX sessions (the first one found)."""
    import onnxruntime as ort

    for obj in vars(getattr(model, "asr", model)).values():
        if isinstance(obj, ort.InferenceSession):
            return list(obj.get_providers())
    return []


_gpu_name_cache: List[Optional[str]] = []


def gpu_name() -> Optional[str]:
    """The NVIDIA graphics card's name, read without starting the GPU."""
    if _gpu_name_cache:
        return _gpu_name_cache[0]
    name = None
    try:
        if sys.platform.startswith("linux"):
            for info in sorted(Path("/proc/driver/nvidia/gpus").glob("*/information")):
                match = re.search(r"^Model:\s*(.+)$", info.read_text(), re.M)
                if match:
                    name = match[1].strip()
                    break
        else:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=2, check=True,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            name = out.strip().splitlines()[0].strip() or None
    except Exception:  # noqa: BLE001 - the name is only shown to the user
        name = None
    _gpu_name_cache.append(name)
    return name


def gpu_status(setting: Any) -> str:
    """One line for Settings: what "Use graphics card" does on this computer."""
    gpu = gpu_provider()
    name = gpu_name()
    if gpu:
        where = f"{name} ({GPU_LABELS[gpu]})" if name else GPU_LABELS[gpu]
        if setting == "off":
            return f"Graphics card available: {where}. Transcription uses the processor."
        return f"Transcription uses {where}. Falls back to the processor if it fails to start."
    if name:
        return (f"Found {name}, but GPU support is not installed. "
                "Install requirements-gpu.txt (see docs/setup.md) to use it.")
    return "No supported graphics card found. Transcription uses the processor."


_shared_engine: Optional[ParakeetEngine] = None
_shared_engine_lock = threading.Lock()


def get_shared_engine() -> ParakeetEngine:
    """The process-wide engine used by live and batch transcription.

    One model copy serves the whole app; creating a ParakeetEngine per caller
    is what used to load the ~2.6 GB model two or three times over.
    """
    global _shared_engine
    if _shared_engine is None:
        with _shared_engine_lock:
            if _shared_engine is None:
                _shared_engine = ParakeetEngine()
    return _shared_engine


def set_shared_engine(engine: Optional[ParakeetEngine]) -> None:
    """Test hook: inject an engine, or pass None to reset the singleton."""
    global _shared_engine
    with _shared_engine_lock:
        _shared_engine = engine


# Backwards-compatible aliases for call sites that used Whisper names.
WhisperError = ParakeetError
WhisperEngine = ParakeetEngine
