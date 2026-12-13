# BU254 visual review

These are real main-window Qt widget captures, using temporary storage and fictional data. The target is on the left of each comparison. Images are joined at original size without cropping, stretching, or masking. The two earliest captures use the existing BU245 fixture at 1440 × 960. Later captures use the BU254 fixture at 1585 × 992 and 1440 × 960. The actual includes Chronicle's title bar. See the accompanying environment files.

| Review | Capture | Findings |
|---|---|---|
| Baseline | [Comparison](compare-baseline.png) | Header strips, boxed Open actions and separate navigation controls differed from the target. |
| First pass | [Comparison](compare-first-pass.png) | Full-card tints and compact expand actions landed. Qt styling overrode the serif headings, and Sessions lost selection in the overview. Large blank card regions remained. |
| Second pass | [Comparison](compare-second-pass.png) | Fixed typography and nav selection. The grid was too compact and the sidebar brand and controls too small. |
| Refined | [Comparison](compare-light-1585-overview.png) | Improved card spacing, primary/supporting column ratio and brand. The grid still ends higher than the reference. Action labels and glyphs differ. Document and conversation rows still lack reference glyphs. |

Agent review of the refined Light overview: layout 21/25, typography 17/20, surfaces 18/20, controls 16/20, spacing 12/15, total 84/100. This is a rubric judgment, not a pixel measurement. The threshold has not passed, so there are no accepted final passes. The Dark and narrow overviews were also inspected. In narrow split Chat, the greeting and Notes action labels clip. The Sessions row keeps the actions visible but truncates metadata at this width.

## Reproduction

From the implementation checkout, repeat with `BU254_MODE=dark` for Dark. Set `CHRONICLE_PYTHON` to the shared environment's Python when running in a separate checkout.

```sh
QT_QPA_PLATFORM=offscreen BU254_MODE=light BU254_CAPTURE=/tmp/bu254 \
  "${CHRONICLE_PYTHON:-python}" -c 'import sys, pytest; from unittest.mock import MagicMock; sys.modules["sounddevice"] = MagicMock(); raise SystemExit(pytest.main(sys.argv[1:]))' \
  -q tests/test_bu254.py
```

The Light and Dark fixture runs each passed both tests. The normal offscreen full suite timed out at 30 seconds before reporting results. In the broader focused run with an in-process audio mock, the BU241 restart check timed out in an unmocked subprocess. This is not a native audio or full-suite pass.

Remaining validation includes a passing overview review and fresh restart review, complete Chat/Sessions/companion and modal state matrix, native text/DPI and recording checks, and owner approval.

The broader focused run reported 83 passed, 5 skipped and 8 failures. Three
behavior assertions (BU242 Settings greeting and two BU244 session routes)
failed identically on the pre-BU254 checkout. The five other failures were
in BU241 subprocess checks. Tests that use an in-process audio mock do not
carry it into child Python processes.
