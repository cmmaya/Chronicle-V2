"""Pieces of the main window, split out of window.py (BU272)."""


class WindowName:
    """Stands in for a name imported by window.py, looked up there on every use.

    Code moved out of window.py keeps working with tests (and callers) that patch
    ``src.app.window.<name>``, e.g. ``QMessageBox`` or ``on_battery``.
    Not usable as a base class or with isinstance.
    """

    def __init__(self, name):
        self._name = name

    def _target(self):
        from .. import window
        return getattr(window, self._name)

    def __getattr__(self, attr):
        return getattr(self._target(), attr)

    def __call__(self, *args, **kwargs):
        return self._target()(*args, **kwargs)
