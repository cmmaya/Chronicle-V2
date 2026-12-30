"""Chronicle's own process priority and resource use (BU182). psutil-free.

Both helpers are best effort: an OS without the API simply reports nothing.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Optional, Tuple

_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
_NORMAL_PRIORITY_CLASS = 0x00000020
_POSIX_NICE_STEP = 5
_original_nice: Optional[int] = None


def set_low_priority(enabled: bool) -> bool:
    """Lower (or restore) Chronicle's priority so the meeting app wins.

    Windows: SetPriorityClass. POSIX: os.setpriority (an unprivileged process
    cannot raise its priority again, so the restore may be refused; that is
    logged by the caller as "stayed low" and is harmless). Returns True when
    the OS accepted the change.
    """
    global _original_nice
    try:
        if sys.platform == "win32":
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetCurrentProcess()
            flag = _BELOW_NORMAL_PRIORITY_CLASS if enabled else _NORMAL_PRIORITY_CLASS
            return bool(kernel32.SetPriorityClass(handle, flag))
        if not hasattr(os, "setpriority"):
            return False
        current = os.getpriority(os.PRIO_PROCESS, 0)
        if enabled:
            if _original_nice is None:
                _original_nice = current
            os.setpriority(os.PRIO_PROCESS, 0, min(19, _original_nice + _POSIX_NICE_STEP))
        elif _original_nice is not None:
            os.setpriority(os.PRIO_PROCESS, 0, _original_nice)
            _original_nice = None
        return True
    except (OSError, AttributeError, ValueError):
        return False


def memory_bytes() -> Optional[int]:
    """Resident memory of this process, or None when the OS can't say."""
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/self/statm") as f:
                return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            ok = ctypes.windll.psapi.GetProcessMemoryInfo(
                kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
            return int(counters.WorkingSetSize) if ok else None
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak if sys.platform == "darwin" else peak * 1024)
    except Exception:  # noqa: BLE001 - optional readout
        return None


class CpuMeter:
    """Chronicle's CPU use since the previous call, as a percent of one core."""

    def __init__(self):
        self._last = (time.monotonic(), self._cpu_seconds())

    @staticmethod
    def _cpu_seconds() -> float:
        times = os.times()
        return times.user + times.system

    def percent(self) -> float:
        now, cpu = time.monotonic(), self._cpu_seconds()
        last_now, last_cpu = self._last
        self._last = (now, cpu)
        return max(0.0, 100.0 * (cpu - last_cpu) / (now - last_now)) if now > last_now else 0.0


def readout(meter: CpuMeter) -> Tuple[str, str]:
    """(status-bar text, tooltip) for the Performance readout."""
    memory = memory_bytes()
    ram = f"{memory / 1024 ** 3:.1f} GB" if memory and memory >= 1024 ** 3 else (
        f"{memory // 1024 ** 2} MB" if memory else "n/a")
    return (f"Chronicle: {ram} memory, {meter.percent():.0f}% CPU",
            "How much memory and processor time Chronicle itself is using right now.")
