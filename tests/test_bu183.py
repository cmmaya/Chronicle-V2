"""BU183 graphics-card transcription: provider choice from the setting and what
ONNX Runtime offers, CPU fallback said once, and the Settings row. No GPU,
model or onnxruntime build is needed: providers and onnx-asr are faked."""
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from src.app import settings_dialog as settings
from src.transcription import parakeet
from src.transcription.parakeet import ParakeetEngine

CPU = "CPUExecutionProvider"
CUDA = "CUDAExecutionProvider"
DML = "DmlExecutionProvider"
TRT = "TensorrtExecutionProvider"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# -- provider choice ------------------------------------------------------------

def test_auto_picks_the_gpu_provider_with_cpu_behind_it():
    assert parakeet.choose_providers("auto", [TRT, CUDA, CPU]) == [CUDA, CPU]
    assert parakeet.choose_providers("auto", [DML, CPU]) == [DML, CPU]


def test_off_and_cpu_only_runtimes_use_the_cpu():
    assert parakeet.choose_providers("off", [CUDA, CPU]) == [CPU]
    assert parakeet.choose_providers("auto", [CPU]) == [CPU]
    assert parakeet.choose_providers("auto", ["AzureExecutionProvider", CPU]) == [CPU]


def test_tensorrt_alone_is_not_used():
    assert parakeet.choose_providers("auto", [TRT, CPU]) == [CPU]


def test_status_line_explains_each_case(monkeypatch):
    monkeypatch.setattr(parakeet, "gpu_name", lambda: "RTX Test")
    monkeypatch.setattr(parakeet, "available_providers", lambda: [CUDA, CPU])
    assert "RTX Test (CUDA)" in parakeet.gpu_status("auto")
    assert "uses the processor" in parakeet.gpu_status("off")
    monkeypatch.setattr(parakeet, "available_providers", lambda: [CPU])
    assert "requirements-gpu.txt" in parakeet.gpu_status("auto")
    monkeypatch.setattr(parakeet, "gpu_name", lambda: None)
    assert parakeet.gpu_status("auto").startswith("No supported graphics card")


# -- engine load and fallback ---------------------------------------------------

class _FakeOnnxAsr:
    """Records the providers of each load; ``fail`` makes GPU loads raise."""

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def load_model(self, name, path, providers=None, **kwargs):
        self.calls.append(providers)
        if self.fail and providers[0] != CPU:
            raise RuntimeError("libcudnn.so.9: cannot open shared object file")
        return SimpleNamespace(asr=SimpleNamespace())


def _engine(monkeypatch, tmp_path, available, use_gpu="auto"):
    monkeypatch.setattr(parakeet, "available_providers", lambda: available)
    monkeypatch.setattr(parakeet, "_preload_gpu_libraries", lambda provider: None)
    engine = ParakeetEngine(model_path=str(tmp_path), quantization=None, use_gpu=use_gpu)
    monkeypatch.setattr(engine, "_session_options", lambda: None)
    return engine


def test_engine_loads_on_the_gpu_when_available(monkeypatch, tmp_path):
    engine = _engine(monkeypatch, tmp_path, [CUDA, CPU])
    fake = _FakeOnnxAsr()
    engine._load_onnx_asr_model(fake)
    assert fake.calls == [[CUDA, CPU]]
    assert engine.device == "gpu"


def test_off_never_touches_the_gpu(monkeypatch, tmp_path):
    engine = _engine(monkeypatch, tmp_path, [CUDA, CPU], use_gpu="off")
    fake = _FakeOnnxAsr()
    engine._load_onnx_asr_model(fake)
    assert fake.calls == [[CPU]]
    assert engine.device == "cpu"


def test_gpu_failure_falls_back_to_cpu_and_says_so_once(monkeypatch, tmp_path):
    engine = _engine(monkeypatch, tmp_path, [CUDA, CPU])
    notices = []
    engine.on_notice = notices.append
    fake = _FakeOnnxAsr(fail=True)
    engine._load_onnx_asr_model(fake)
    engine._load_onnx_asr_model(fake)  # e.g. reloaded after an idle unload
    assert fake.calls == [[CUDA, CPU], [CPU], [CUDA, CPU], [CPU]]
    assert engine.device == "cpu"
    assert len(notices) == 1 and "processor" in notices[0]


def test_use_gpu_change_waits_for_the_next_load():
    engine = ParakeetEngine(intra_threads=4, quantization=None, use_gpu="auto")
    engine._loaded, engine._model, engine._loaded_quantization = True, object(), None
    assert engine.configure(use_gpu="auto") is False
    assert engine.configure(use_gpu="off") is True
    assert engine.use_gpu == "auto"
    engine.unload()
    engine._apply_pending()
    assert engine.use_gpu == "off"


# -- settings row -----------------------------------------------------------------

def test_settings_row_saves_and_explains(app, monkeypatch):
    monkeypatch.setattr(parakeet, "gpu_name", lambda: "RTX Test")
    monkeypatch.setattr(parakeet, "available_providers", lambda: [CUDA, CPU])
    prefs, applied = {}, []
    window = SimpleNamespace(
        _get_preference=lambda key, default=None: prefs.get(key, default),
        _set_preference=prefs.__setitem__,
        apply_performance_settings=lambda: applied.append(dict(prefs)),
    )
    card = settings._BackgroundWorkCard(window)
    assert card.gpu.currentData() == "auto"
    assert "RTX Test" in card.gpu_status.text()
    card.gpu.setCurrentIndex(card.gpu.findData("off"))
    assert prefs["use_gpu"] == "off" and applied
    assert "uses the processor" in card.gpu_status.text()
