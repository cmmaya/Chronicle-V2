"""The Settings preferences draft, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from copy import deepcopy


class PreferencesDraft:
    """Keep edits local to Settings and merge only changed keys when saving."""

    def __init__(self, window):
        self._original = window._read_preferences()
        self._defaults = {}
        self._edits = {}

    def original_value(self, key):
        return self._original.get(key, self._defaults.get(key))

    @property
    def changes(self):
        return {key: value for key, value in self._edits.items()
                if value != self.original_value(key)}

    def _read_preferences(self):
        return {**self._original, **self._edits}

    def _get_preference(self, key, default=None):
        if key not in self._original:
            self._defaults.setdefault(key, default)
        return self._edits.get(key, self._original.get(key, default))

    def _set_preference(self, key, value):
        self._edits[key] = deepcopy(value)

    def _update_preferences(self, values):
        for key, value in values.items():
            self._set_preference(key, value)
