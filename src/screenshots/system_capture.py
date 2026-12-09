"""Region capture that works on Wayland as well as on Windows/X11.

Qt cannot read the screen on Wayland compositors (Hyprland, Sway, GNOME,
KDE): ``QScreen.grabWindow(0)`` returns an empty pixmap there. On Wayland we
ask the system tools instead: ``slurp`` lets the user drag a region and
``grim`` captures it. Elsewhere the Qt snipping overlay is used as before.

Everything runs asynchronously through ``QProcess`` so the UI thread never
waits on the user dragging a region.
"""
import logging
import os
import shutil
import sys

from PySide6.QtCore import QEventLoop, QObject, QProcess, Signal
from PySide6.QtGui import QGuiApplication, QImage

logger = logging.getLogger(__name__)

MISSING_TOOLS = ("Screenshots on Wayland need grim and slurp. "
                 "Install them (e.g. sudo pacman -S grim slurp) and try again.")


def is_wayland() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    app = QGuiApplication.instance()
    if app is not None and QGuiApplication.platformName() == "wayland":
        return True
    # Under XWayland Qt runs on xcb but still cannot see other windows.
    return os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def wayland_tools():
    """Paths of (slurp, grim), or None when either is missing."""
    slurp, grim = shutil.which("slurp"), shutil.which("grim")
    return (slurp, grim) if slurp and grim else None


class RegionGrabber(QObject):
    """Let the user pick a screen region; emits exactly one of the signals."""

    captured = Signal(QImage)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = None

    def start(self):
        if not is_wayland():
            self._start_overlay()
            return
        tools = wayland_tools()
        if tools is None:
            logger.warning("Screenshot: grim or slurp is missing")
            self.failed.emit(MISSING_TOOLS)
            return
        logger.info("Screenshot: waiting for a region from %s", tools[0])
        self._grim = tools[1]
        # A dark tint and an orange frame make the picker easy to notice.
        self._run(tools[0], ["-d", "-b", "00000066", "-c", "ff9f1cff", "-w", "2"],
                  self._on_region)

    def cancel(self):
        """Stop picking (the user pressed Cancel); emits ``cancelled``."""
        process, self._process = self._process, None
        if process is not None and process.state() != QProcess.NotRunning:
            process.finished.disconnect()
            process.kill()
            process.waitForFinished(1000)
            logger.info("Screenshot: cancelled from the app")
            self.cancelled.emit()

    def _run(self, program, args, done):
        process = self._process = QProcess(self)

        def finished(code, _status):
            # When the app closes mid-pick Qt deletes the process first.
            if self._process is not process:
                return
            try:
                done(process, code)
            except RuntimeError:
                pass

        process.finished.connect(finished)
        # Empty stdin: when stdin is a pipe, slurp first reads preset regions
        # from it and would wait there forever without showing its overlay.
        process.setStandardInputFile(QProcess.nullDevice())
        process.errorOccurred.connect(
            lambda error: error == QProcess.FailedToStart and self.failed.emit(
                f"Could not start {os.path.basename(program)}."))
        process.start(program, args)

    def _on_region(self, process, code):
        geometry = bytes(process.readAllStandardOutput()).decode().strip()
        if code != 0 or not geometry:
            logger.info("Screenshot: region picking cancelled (slurp exit %s)", code)
            self.cancelled.emit()  # Esc or right click in slurp
            return
        self._run(self._grim, ["-g", geometry, "-t", "png", "-"], self._on_image)

    def _on_image(self, process, code):
        image = QImage.fromData(bytes(process.readAllStandardOutput()), "PNG")
        if code != 0 or image.isNull():
            error = bytes(process.readAllStandardError()).decode(errors="replace").strip()
            logger.warning("Screenshot: grim failed (exit %s): %s", code, error)
            self.failed.emit(f"Could not capture the screen. {error}".strip())
            return
        logger.info("Screenshot: captured %sx%s", image.width(), image.height())
        self.captured.emit(image)

    def _start_overlay(self):
        from .snipping import SnippingOverlay

        result = {}
        try:
            overlay = SnippingOverlay(
                on_region_selected=lambda rect, image, _dir: result.update(image=image.copy(rect)))
        except RuntimeError as error:
            self.failed.emit(str(error))
            return
        if overlay.full_image.isNull():
            self.failed.emit("Could not read the screen.")
            return
        overlay.exec()
        image = result.get("image")
        if image is None or image.isNull():
            self.cancelled.emit()
        else:
            self.captured.emit(image)


def grab_region_blocking(parent=None):
    """Run a RegionGrabber in a local event loop (like ``QDialog.exec``).

    Returns the QImage, or None when cancelled; raises RuntimeError on failure.
    """
    grabber = RegionGrabber(parent)
    loop = QEventLoop()
    result = {}
    grabber.captured.connect(lambda image: (result.update(image=image), loop.quit()))
    grabber.cancelled.connect(loop.quit)
    grabber.failed.connect(lambda message: (result.update(error=message), loop.quit()))
    grabber.start()
    if not result:  # the overlay path finishes synchronously
        process = grabber._process
        if process is not None:
            loop.exec()
    grabber.deleteLater()
    if "error" in result:
        raise RuntimeError(result["error"])
    return result.get("image")
