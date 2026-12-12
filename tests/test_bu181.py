"""BU181 hardware check with synthetic profiles and no model downloads."""
import json
import threading

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src import hardware
from src.app import setup_wizard as sw
from src.app.settings_dialog import _HardwareCard


@pytest.mark.parametrize(
    "ram,available,cores,vnni,gpu,mode,precision",
    [
        (8, 5, 4, False, False, "light", "fp32"),
        (8, 5, 4, True, False, "light", "int8"),
        (16, 8, 8, False, False, "live", "fp32"),
        (16, 2, 8, False, False, "light", "fp32"),
        (32, 20, 12, True, True, "live", "fp32"),
    ],
)
def test_recommendation(ram, available, cores, vnni, gpu, mode, precision):
    profile = hardware.HardwareProfile(
        total_ram=ram * hardware.GIB, free_ram=available * hardware.GIB,
        cpu_cores=cores, avx2=True, avx_vnni=vnni, cuda=gpu,
    )
    result = hardware.recommend(profile)
    assert (result.mode, result.engine, result.precision) == (mode, "parakeet", precision)
    assert f"{ram} GB" in result.reason


def test_missing_probe_data_uses_conservative_recommendation(monkeypatch):
    def missing(*_args):
        raise OSError("unavailable")

    monkeypatch.setattr(hardware.sys, "platform", "linux")
    monkeypatch.setattr(hardware.os, "cpu_count", missing)
    monkeypatch.setattr(hardware.Path, "read_text", missing)
    monkeypatch.setattr(hardware.Path, "is_file", missing)
    monkeypatch.setattr(hardware.Path, "iterdir", missing)
    profile = hardware.probe()
    assert profile == hardware.HardwareProfile()
    result = hardware.recommend(profile)
    assert (result.mode, result.engine, result.precision) == ("light", "parakeet", "fp32")
    assert "couldn’t check" in result.reason


def test_linux_probe_reads_synthetic_hardware(monkeypatch, tmp_path):
    meminfo = tmp_path / "meminfo"
    cpuinfo = tmp_path / "cpuinfo"
    meminfo.write_text("MemTotal: 8388608 kB\nMemAvailable: 5242880 kB\n")
    cpuinfo.write_text("flags : avx2 avx_vnni\nflags : avx2 avx_vnni\n")
    nvidia = tmp_path / "nvidia"
    nvidia.touch()
    power = tmp_path / "power_supply"
    battery = power / "BAT0"
    battery.mkdir(parents=True)
    (battery / "type").write_text("Battery\n")
    (battery / "present").write_text("1\n")
    files = {"/proc/meminfo": meminfo, "/proc/cpuinfo": cpuinfo,
             "/proc/driver/nvidia/version": nvidia, "/sys/class/power_supply": power}
    monkeypatch.setattr(hardware.sys, "platform", "linux")
    monkeypatch.setattr(hardware, "Path", files.__getitem__)
    monkeypatch.setattr(hardware.os, "cpu_count", lambda: 8)
    assert hardware.probe() == hardware.HardwareProfile(
        total_ram=8 * hardware.GIB, free_ram=5 * hardware.GIB, cpu_cores=8,
        avx2=True, avx_vnni=True, cuda=True, battery=True,
    )


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _wait_for(condition):
    for _ in range(100):
        if condition():
            return
        QTest.qWait(10)
    pytest.fail("Hardware check did not deliver a result")


@pytest.mark.parametrize("existing,choice,expected", [
    ({}, "recommended", {"processing_mode": "light", "transcription_engine": "parakeet"}),
    ({}, "live", {"processing_mode": "live", "transcription_engine": "parakeet"}),
    ({"processing_mode": "live", "transcription_engine": "groq"}, "keep",
     {"processing_mode": "live", "transcription_engine": "groq"}),
])
def test_wizard_checks_off_thread_and_saves_choice(app, monkeypatch, tmp_path, existing, choice, expected):
    prefs = tmp_path / "preferences.json"
    prefs.write_text(json.dumps({"speaker_display_name": "Morgan", **existing}))
    monkeypatch.setattr(sw.paths, "preferences_path", lambda: prefs)
    worker_ids = []

    def profile():
        worker_ids.append(threading.get_ident())
        return hardware.HardwareProfile(8 * hardware.GIB, 5 * hardware.GIB, 4)

    monkeypatch.setattr(hardware, "probe", profile)
    wizard = sw.SetupWizard([sw.DISPLAY_NAME])
    wizard.show()
    page = wizard.pages[sw.HARDWARE]
    assert wizard.currentPage() is page
    assert not page.isComplete()
    _wait_for(page.isComplete)
    assert worker_ids and worker_ids[0] != threading.get_ident()
    assert "Light mode" in page.message.text()
    assert page.mode.currentData() == ("keep" if existing else "recommended")
    page.mode.setCurrentIndex(page.mode.findData(choice))
    wizard.next()
    assert wizard.currentPage() is wizard.pages[sw.DISPLAY_NAME]
    assert json.loads(prefs.read_text()) == {"speaker_display_name": "Morgan", **expected}
    wizard.close()


def test_settings_check_can_be_rerun(app, monkeypatch):
    profiles = iter([
        hardware.HardwareProfile(8 * hardware.GIB, 5 * hardware.GIB, 4),
        hardware.HardwareProfile(16 * hardware.GIB, 8 * hardware.GIB, 8),
    ])
    monkeypatch.setattr(hardware, "probe", lambda: next(profiles))
    card = _HardwareCard()
    for mode in ("Light mode", "Live mode"):
        card.check_button.click()
        assert not card.check_button.isEnabled()
        _wait_for(card.check_button.isEnabled)
        assert mode in card.result.text()
