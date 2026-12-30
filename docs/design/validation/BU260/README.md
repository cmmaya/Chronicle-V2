# BU260 Qt validation

| Theme | 1240 × 960 logical px | 760 × 960 logical px |
| --- | --- | --- |
| Light | [Wide](chat-light-1240.png) | [Narrow](chat-light-760.png) |
| Dark | [Wide](chat-dark-1240.png) | [Narrow](chat-dark-760.png) |

The captures use the desktop Chat workspace, rendered by Qt offscreen at DPR 1,
with an in-memory conversation and synthetic answer text. Each theme starts in
a fresh process, as on app launch. The rendered body uses Noto Serif at 17
logical pixels. The tag text contrast is 7.19:1 in Light and 9.90:1 in Dark.
Both widths show a compact right-aligned user message, a heading, bold Markdown,
two citation groups, a range and italic quotes. The narrow captures scroll to
show the rest of the answer and attribution.

Use the existing Python environment to reproduce the captures. The fixture
mocks audio at import.

```bash
for mode in light dark; do
  BU260_CAPTURE_MODE="$mode" BU260_CAPTURE_DIR="$PWD/docs/design/validation/BU260" \
    bash docs/design/validation/BU255/capture.sh -q \
    "tests/test_bu260.py::test_qt_chat_fonts_wrap_layout_and_preserve_hover[$mode]"
done
```

## Test results

- BU260, BU259 and BU252 in the integrated checkout: 23 passed with audio mocked.
- The isolated companion regression run added BU225, BU227 and BU228: 61
  passed, with one BU225 Settings fixture failing because its mock lacks the
  existing `draft` attribute.
- The BU150 document regression also hit an existing stale mock. Its function
  signature lacks the saved sent-time keyword used by the conversation loader.
- Full pytest collection with audio mocked stopped in `tests/test_summary.py`
  (requires a local database with a sessions table) and `tests/test_system_audio.py`
  (requires a running PulseAudio server).
- The owner checks below use the normal app and an ordinary answer request.
  Validation used fixtures and made no paid requests.

## Owner checks

1. In the desktop app, ask an original built-in mode about a recorded session
   with two passages. Check that a response following the citation convention
   shows each quiet green timestamp beside its own source, with quoted text in
   italics immediately underneath. Check both Light and Dark and shrink the pane.
2. Confirm that you can select the answer and hover the question for its sent
   time. In the companion, check that a timestamp tag opens the relevant
   transcript moment and a screenshot link still opens its screenshot.
3. Reopen the conversation and switch to a custom answer mode. Saved answers and
   custom-mode replies use ordinary Markdown. Reopening preserves the underlying
   text and the sent-time tooltip.

## Rounded-pill refinement

The owner’s timestamp range is now centered inside a rounded green pill.
Qt rich text does not support CSS border-radius, so a cached 2× inline image
provides the rounded background and centered glyphs. Companion jump links still
wrap the tag; the original timestamp stays in source text and the image alt.
Fresh focused run: 23 passed (BU260, BU259, BU252).
![Rounded timestamp range](timestamp-pill.png)
