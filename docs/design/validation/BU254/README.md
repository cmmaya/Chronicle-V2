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

## Owner review package

The follow-up fixes narrow split layout, including the Chat greeting, question
input, answer mode selector, home actions, and Notes toolbar. Sessions metadata
now wraps. The companion composer keeps both document and question controls
inside the frame at 340 × 480. The overview is closer to v3 in card heights,
typography, and row icons. Both review captures are fresh real widgets, made in
separate Python processes that each open the same deterministic fixture.

| Review | Layout /25 | Type /20 | Surfaces /20 | Controls /20 | Spacing /15 | Total |
|---|---:|---:|---:|---:|---:|---:|
| Codex, [first final capture](review1/target-comparison.png) | 23 | 18 | 19 | 19 | 14 | **93/100** |
| Codex, [fresh process capture](review2/target-comparison.png) | 23 | 18 | 19 | 19 | 14 | **93/100** |

First review found the left/right grid and composer close to v3, the Notes and
Transcript cards landing slightly lower, and smaller sidebar type. Card colors,
serif hierarchy, the four expand controls, single navigation track, and ghost
actions matched the rubric. The second review independently verified the same
layout and wrap, selected Sessions while viewing the overview, visible ghost
actions, and the borderless tinted cards. The different fixture text, slightly
lighter selected-pill edge, and window title bar remain visible. Neither pass
had a mandatory rejection. These are reviewer scores, not pixel percentages or
owner approval.

The [review1 folder](review1/) also contains Light and Dark overviews at 1585 ×
992 and 1440 × 960, prepared and processing states, all four focused sources,
Back with an unsent draft, history modal, hover/focus/pressed/disabled examples,
Chat home/saved/full-width/split views, Sessions list/cards/search/long title,
and Settings and Start Session spot checks. At 900 × 780 the greeting wraps,
the composer and answer-mode control read in full, Notes actions fit, and
Sessions metadata wraps. The [companion captures](companion/) show both
appearances at 340 × 480 in idle, simulated recording and stopped states,
including Notes, Transcript, Chat and answer feedback.

[Scaling evidence](scaling/) uses fresh Qt renders at scale factors 1.25, 1.5
and 2 on the included enlarged offscreen display. Run the main capture command
with `QT_QPA_PLATFORM=offscreen:configfile=/absolute/path/to/virtual-screen.json`
and the matching `QT_SCALE_FACTOR`. The narrow split was also inspected at a
higher Qt DPI. These are offscreen checks. Native display scaling at 100%,
125%, 150% and 200%, OS text sizing and real recording remain owner checks.

Review test runs with audio mocked: BU254 had three passes in each of the two
Light runs and the Dark run. The minimum companion render test passed in each
appearance. The expanded focused run across BU242/243/244/245/248/251/252/254
had 62 passed, 5 skipped and the three baseline failures above. The normal
`QT_QPA_PLATFORM=offscreen timeout 30s python -m pytest` exited 124 before
reporting results.

Owner check: compare the two Light samples against the v3 image on the left,
confirm the Dark contrast and narrow layout on your display, and expand each
source and use Back with an unsent question. Then check split tabs and the
companion during a real recording. Confirm whether the final overview is close
enough to the approved reference.
