# BU242 actual main-window renders

Ten 1440 × 960 Qt widget captures: Light/Dark home, saved conversation,
Sessions while recording another session, return to retained Chat, and cleared
Any session while recording. Fictional fixture data and a fake session manager;
these do not prove real microphone/system capture or Windows accessibility.
The home greeting/composer sits above the midpoint, following approved A+D.

The PNGs live under this allowed workspace subtree to keep BU242 within its
Allowed Files. They are validation evidence, not runtime assets.

From the repository root, reuse the main Python environment. Create a null ALSA
configuration for headless PortAudio discovery (not an app setting):

```sh
cat > /tmp/chronicle-bu242-alsa.conf <<'ALSA'
pcm.!default { type null }
ctl.!default { type hw card 999 }
ALSA
```

For each mode, activate the theme **before importing the UI**, matching main.py:

```sh
ALSA_CONFIG_PATH=/tmp/chronicle-bu242-alsa.conf QT_QPA_PLATFORM=offscreen PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 BU242_RENDER_MODE=light BU242_RENDER_DIR=src/app/workspace/validation/bu242-renders /home/moncho/work/app-projects/chronicle/.venv312/bin/python -c 'from src.app import theme; theme.activate("light"); import pytest; raise SystemExit(pytest.main(["tests/test_bu242.py", "-q"]))'
```

Use `dark` for both mode values for the other run. Ordinary pytest skips the
explicit render test so it cannot overwrite evidence with import-cached legacy
colours. Each mode's six behaviour tests also run. Inspect all captures at full
size for readable scope/greeting/status, neutral answers, matching toolbar height,
retained draft and session scope, and absence of invented live content.

Earlier `/tmp/chronicle-bu242-renders` captures were overwritten by an overlapping
full-suite run before the explicit-render guard existed. The committed images
here supersede those captures; no navy/neon Light image is accepted as evidence.
