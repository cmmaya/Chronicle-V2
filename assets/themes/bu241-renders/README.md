# BU241 runtime evidence

Actual offscreen Qt companion widgets at 420 × 760, generated from a temporary
SQLite database and fake recording manager. Both modes include idle, Notes,
Transcript, empty Chat, completed answer, loading answer, error answer and stopped retained Chat.
All sixteen PNGs were visually inspected at native size. These are runtime
screenshots, not replacements for the approved BU239/BU240 design studies.

Header-only accents, neutral reading/answers, solid icons, compact 110 px switch
and title hierarchy follow the approved design. Remaining state treatments,
legacy mapping (Classic → Light; Synthwave/Corporate → Dark), startup-only system
resolution and the temporary null audio configuration are implementation choices
under the owner's delegation, not additional owner visual approvals.

Reproduce from the repository root (Python from the shared environment):

```sh
cat > /tmp/chronicle-bu241-alsa.conf <<'ALSA'
pcm.!default { type null }
ctl.!default { type hw card 999 }
ALSA
export QT_QPA_PLATFORM=offscreen
export ALSA_CONFIG_PATH=/tmp/chronicle-bu241-alsa.conf
export JACK_NO_START_SERVER=1
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export BU241_RENDER_DIR=assets/themes/bu241-renders
for mode in light dark; do
  BU241_RENDER_MODE="$mode" /home/moncho/work/app-projects/chronicle/.venv312/bin/python -c '
import os
from src.app import theme
theme.activate(os.environ["BU241_RENDER_MODE"])
import pytest
raise SystemExit(pytest.main(["tests/test_bu241.py::test_render_companion_states", "-q"]))'
done
```

The ALSA override exists only in the test process environment; it does not edit
Chronicle audio settings or prove real audio capture. Without it PortAudio import
can hang during collection. See the BU241 validation record for full-suite
failures and pending real Windows/audio/scaling/screen-reader checks.
