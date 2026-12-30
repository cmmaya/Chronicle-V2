# BU262 Qt validation

[Light suggestions](light-suggestions.png) · [Dark suggestions](dark-suggestions.png)

Qt rendered the Chat header suggestions using synthetic sessions in an
in-memory database with the offscreen platform at DPR 1. Both captures show a
keyboard-selected row, five rows in timestamp order, secondary dates and an
elided long title. Each theme ran in a fresh process.

## Test results

Integrated main-checkout verification: **5 passed, 1 skipped per theme** in Light
and Dark (BU262 plus BU255 search regression). The skip is the opt-in capture.

- BU262 and the BU255 search regression passed offscreen in Light and Dark with
  sounddevice mocked (5 passed, 1 opt-in screenshot test skipped per run). Tests
  cover navigation, empty results, keyboard focus, five newest by session
  timestamp, clearing, case-insensitive name filtering, larger type and mouse
  and keyboard selection of identical names and dates.
- Broader checks reproduced existing BU242 splitter-state and greeting
  preference failures and a BU119 mute-icon fixture failure with the baseline
  window.
- Full pytest collection with audio mocked stopped in `tests/test_summary.py`
  (missing local sessions table) and `tests/test_system_audio.py` (PulseAudio
  unavailable). Native sounddevice startup also stalled the unmocked Qt run.

To reproduce the captures from the repo:

```bash
for mode in light dark; do
  BU262_CAPTURE="$PWD/docs/design/validation/BU262" QT_QPA_PLATFORM=offscreen \
    python -c 'import sys, pytest; from unittest.mock import MagicMock; sys.modules["sounddevice"] = MagicMock(); from src.app import theme; theme.activate(sys.argv[1]); raise SystemExit(pytest.main(["-q", "tests/test_bu262.py"]))' "$mode"
done
```

## Owner checks

1. In Desktop Chat, click the chevron next to **Find a session** and verify it
   opens the existing **Sessions** workspace. Return to Chat and verify any
   unsent draft is still present.
2. Click or Tab into **Find a session**. Check that the five most recent
   sessions appear in time order, or all sessions if you have fewer. Type part
   of a title, check the matches, and clear the query to see the recent list
   again. Choose a result with **Up/Down** and **Enter** or a click and confirm
   Chat switches to that session. Press **Escape** on an open list and verify
   the current scope stays selected.
3. Repeat with **Light** and **Dark** at your normal and narrow window widths.
   Verify the selection is easy to identify, dates are readable and hovering an
   elided title shows the full name.
