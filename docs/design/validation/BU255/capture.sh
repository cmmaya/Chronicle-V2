#!/usr/bin/env bash
set -euo pipefail
export QT_QPA_PLATFORM="${BU255_QT_PLATFORM:-offscreen}"
export BU255_CAPTURE="${BU255_CAPTURE:-/tmp/chronicle-bu255-capture}"
exec "${CHRONICLE_PYTHON:-python}" -c 'import sys, pytest; from unittest.mock import MagicMock; sys.modules["sounddevice"] = MagicMock(); raise SystemExit(pytest.main(sys.argv[1:]))' "$@"
