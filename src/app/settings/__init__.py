"""Settings cards and pages, split out of settings_dialog.py (BU273).

New Settings cards go in a new module here; ``settings_dialog.py`` keeps the dialog shell.
"""


class SettingsName:
    """Stands in for a name of settings_dialog.py, looked up there on every use.

    Code moved out of settings_dialog.py keeps working with tests (and callers) that patch
    ``src.app.settings_dialog.<name>``, e.g. ``on_battery``.
    Not usable as a base class or with isinstance.
    """

    def __init__(self, name):
        self._name = name

    def _target(self):
        from .. import settings_dialog
        return getattr(settings_dialog, self._name)

    def __getattr__(self, attr):
        return getattr(self._target(), attr)

    def __call__(self, *args, **kwargs):
        return self._target()(*args, **kwargs)
