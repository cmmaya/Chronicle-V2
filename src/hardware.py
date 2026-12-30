"""Fast, best-effort hardware inventory. Call probe from a background worker."""
from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

GIB = 1024 ** 3


@dataclass(frozen=True)
class HardwareProfile:
    total_ram: int | None = None
    free_ram: int | None = None  # Available to applications, including reclaimable memory.
    cpu_cores: int | None = None  # Logical cores.
    avx2: bool | None = None
    avx_vnni: bool | None = None
    cuda: bool | None = None
    directml: bool | None = None
    metal: bool | None = None
    battery: bool | None = None


@dataclass(frozen=True)
class Recommendation:
    mode: str
    engine: str
    precision: str
    reason: str


def _best_effort(read, default=None):
    try:
        return read()
    except Exception:
        # A missing OS API, unreadable device or unexpected OS output is optional.
        return default


def _linux_memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            values[key] = int(value.split()[0]) * 1024
    return values.get("MemTotal"), values.get("MemAvailable")


def _linux_cpu():
    flags = [set(line.split(":", 1)[1].split())
             for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.partition(":")[0].strip() == "flags"]
    if not flags:
        return None, None
    common = set.intersection(*flags)
    return "avx2" in common, bool(common & {"avx_vnni", "avxvnni"})


def _linux_battery():
    return any(
        (supply / "type").read_text().strip() == "Battery"
        and (not (supply / "present").exists()
             or (supply / "present").read_text().strip() == "1")
        for supply in Path("/sys/class/power_supply").iterdir()
    )


def _windows_memory():
    import ctypes

    # MEMORYSTATUSEX: two DWORDs followed by seven DWORDLONGs.
    status = (ctypes.c_uint64 * 8)()
    ctypes.cast(status, ctypes.POINTER(ctypes.c_uint32))[0] = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return status[1], status[2]
    return None, None


def _windows_battery():
    import ctypes

    status = (ctypes.c_ubyte * 12)()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        flags = status[1]
        return None if flags == 255 else not bool(flags & 128)
    return None


def _windows_gpu():
    import winreg

    # Video maps contain the installed display drivers. Generic and virtual
    # adapters do not provide evidence of a hardware DirectML adapter.
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\VIDEO") as video:
        adapters = [winreg.EnumValue(video, i)[1]
                    for i in range(winreg.QueryInfoKey(video)[1])]
    vendors = set()
    for adapter in set(adapters):
        key = adapter.removeprefix("\\Registry\\Machine\\")
        if key == adapter:
            continue
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as driver:
                adapter_id = winreg.QueryValueEx(driver, "MatchingDeviceId")[0]
        except OSError:
            continue
        vendors.update(re.findall(r"ven_(10de|1002|8086|1414|17cb)", adapter_id.lower()))
    cuda = "10de" in vendors and (Path(os.environ["SystemRoot"]) / "System32/nvcuda.dll").is_file()
    return cuda, bool(vendors - {"1414"})


def _mac_command(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=1).stdout


def _mac_free_memory():
    output = _mac_command("/usr/bin/vm_stat")
    page_size = int(re.search(r"page size of (\d+) bytes", output)[1])
    pages = re.findall(r"^Pages (?:free|inactive|speculative):\s+(\d+)", output, re.M)
    return sum(map(int, pages)) * page_size if pages else None


def _mac_cpu():
    if platform.machine() == "arm64":
        return False, False
    flags = _mac_command("/usr/sbin/sysctl", "-n", "machdep.cpu.leaf7_features").lower().split()
    return "avx2" in flags, bool(set(flags) & {"avx_vnni", "avxvnni"})


def _windows_cpu():
    import ctypes
    from numpy._core._multiarray_umath import __cpu_features__

    avx2 = bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
    vnni = __cpu_features__.get("AVXVNNI", __cpu_features__.get("AVX_VNNI"))
    return avx2, vnni if avx2 else False


def probe() -> HardwareProfile:
    """Read local OS information without loading a model or initializing a GPU."""
    cores = _best_effort(os.cpu_count)
    if sys.platform.startswith("linux"):
        total, free = _best_effort(_linux_memory, (None, None))
        avx2, vnni = _best_effort(_linux_cpu, (None, None))
        cuda = _best_effort(lambda: Path("/proc/driver/nvidia/version").is_file())
        return HardwareProfile(total, free, cores, avx2, vnni, cuda,
                               battery=_best_effort(_linux_battery))
    if sys.platform == "win32":
        total, free = _best_effort(_windows_memory, (None, None))
        avx2, vnni = _best_effort(_windows_cpu, (None, None))
        cuda, directml = _best_effort(_windows_gpu, (None, None))
        return HardwareProfile(total, free, cores, avx2, vnni, cuda, directml,
                               battery=_best_effort(_windows_battery))
    if sys.platform == "darwin":
        total = _best_effort(lambda: int(_mac_command("/usr/sbin/sysctl", "-n", "hw.memsize")))
        free = _best_effort(_mac_free_memory)
        avx2, vnni = _best_effort(_mac_cpu, (None, None))
        metal = _best_effort(lambda: platform.machine() == "arm64" or
                             "Metal Support:" in _mac_command("/usr/sbin/system_profiler", "SPDisplaysDataType"))
        battery = _best_effort(lambda: "InternalBattery" in _mac_command("/usr/bin/pmset", "-g", "batt"))
        return HardwareProfile(total, free, cores, avx2, vnni, metal=metal, battery=battery)
    return HardwareProfile(cpu_cores=cores)


def recommend(profile: HardwareProfile) -> Recommendation:
    """Recommend local recording defaults. Compact precision is a candidate for BU182."""
    total = profile.total_ram
    available = profile.free_ram
    cores = profile.cpu_cores
    if not total or available is None or not cores:
        return Recommendation("light", "parakeet", "fp32",
                              "We couldn’t check all your computer’s details. We recommend Light mode "
                              "to reduce the work your computer does while recording.")
    memory = f"Your computer has about {total / GIB:.0f} GB of memory."
    if total < 12 * GIB or available < 4 * GIB or cores < 4:
        precision = "int8" if profile.avx2 and profile.avx_vnni else "fp32"
        return Recommendation("light", "parakeet", precision,
                              f"{memory} We recommend Light mode to reduce the work your computer "
                              "does while recording. If you need live transcripts, you can set up "
                              "cloud transcription in Settings.")
    return Recommendation("live", "parakeet", "fp32",
                          f"{memory} You have enough memory and CPU cores for Live mode, "
                          "which transcribes on your computer while you record.")
