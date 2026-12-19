"""Battery detection for Settings, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
import sys
from pathlib import Path


def on_battery():
    """True on battery, False on mains, or None if battery status is unavailable."""
    if sys.platform == "win32":
        import ctypes

        # SYSTEM_POWER_STATUS is four bytes followed by two DWORDs.
        status = (ctypes.c_ubyte * 12)()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            ac, flags = status[:2]
            if ac in (0, 1) and flags != 255 and not flags & 128:
                return ac == 0
    elif sys.platform.startswith("linux"):
        try:
            supplies = Path("/sys/class/power_supply")
            batteries = [s for s in supplies.iterdir()
                         if (s / "type").read_text().strip() == "Battery"
                         and (not (s / "present").exists()
                              or (s / "present").read_text().strip() == "1")]
            states = {(battery / "status").read_text().strip() for battery in batteries}
        except OSError:
            return None
        if "Charging" in states:
            return False
        if "Discharging" in states:
            return True
        if states and states <= {"Full", "Not charging"}:
            # A full battery may be powering the machine. Check external power.
            try:
                online = [p.read_text().strip() for p in supplies.glob("*/online")]
            except OSError:
                return None
            if online and all(value in ("0", "1") for value in online):
                return "1" not in online
    return None
