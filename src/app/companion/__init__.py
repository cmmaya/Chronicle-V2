"""The companion window (Phase P, BU223): the small window you live in
during a meeting - Notes, Transcript and Chat about the live session.

Pieces:

- :class:`~.bridge.CompanionBridge` - the only object the companion talks
  to (session start/stop/rename, live transcript records, prefs, db,
  assistant service). The main window creates one and keeps it in sync.
- :class:`~.window.CompanionWindow` - the shell: top bar, title, chips, the
  view stack and the bottom bar with the view switcher and "Ask anything".
- :mod:`.views` - :class:`~.views.CompanionView`, the view registry
  (``notes``, ``transcript``, ``chat``; one module each) and the icon set.
  Its docstring is the guide for writing a view.

Design rule (owner): the companion stays simple. Customisation, pickers and
granular data belong in the main window and Settings.
"""
from .bridge import CompanionBridge
from .views import VIEW_NAMES, CompanionView, companion_icon
from .window import CompanionWindow

__all__ = ["CompanionBridge", "CompanionView", "CompanionWindow", "VIEW_NAMES", "companion_icon"]
