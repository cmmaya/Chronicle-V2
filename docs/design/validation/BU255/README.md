# BU255 visual review

The selected reference is `docs/design/proposals/workspace-teal-v1.png` (1586 ×
992, SHA-256 `c2178c5ce00c462ef18fa0c3b31924ca9737758aa754c313da7441158d723e06`).
Comparison images put the unchanged reference on the left and the running Qt
widget capture on the right at their original sizes. The baseline and first
implementation use the existing 1440 × 960 BU254 conversation fixture.
Subsequent scoring uses the 1586 × 992 BU255 empty split workspace fixture.
The native window controls, actual phrasing and a disabled empty Send action
account for deliberate differences from the reference.

| Round | Capture | Observation and correction |
|---|---|---|
| Baseline | [Comparison](captures/baseline-comparison.png) | Scope stretched across the toolbar. Search, action and date were visually disconnected. Panels and Notes editor had square corners. |
| First implementation | [Comparison](captures/review1-comparison.png) | One search field, blue/sage strips and rounding in place. Scope had no distinct boundary and the editor actions needed icons. Added scoped chrome, icons and representative empty fixture. |
| Empty split refinement | [Comparison](captures/review3-comparison.png) | Reference framing achieved. Scope arrow looked like a dash. Narrow quick actions clipped and the composer sat too high. Corrected glyph, action reflow and vertical spacing. |
| Candidate and restart | [Comparison](captures/candidate1-comparison.png) and [restart comparison](captures/candidate2-comparison.png) | Light and Dark reviewed. A separate enlarged-text capture exposed a square editor after changing notes font size and a narrow draft viewport. Moved Notes chrome to its parent and let the composer editor grow. |
| Current and fresh process | [Comparison](captures/final-light-comparison.png) and [restart comparison](captures/final-restart-comparison.png) | Normal framing, [reopen](captures/final-reopened.png), [Dark](captures/final-dark.png), [narrow](captures/final-narrow.png), [Light larger text](captures/large-text-light.png) and [Dark larger text](captures/large-text-dark.png). |

Current Light rubric and fresh-process rubric each score **88/100**. This is
visual judgment from the comparisons. No pixel-similarity measurement was used.

| Category | Both scores | Finding |
|---|---:|---|
| Geometry | 18/20 | Balanced split and consistent outer radii. Tab-to-content join is flatter and the inner Notes outline more inset than the reference. |
| Color | 19/20 | Teal primaries, muted blue and sage strips, warm sidebar and white canvas. Finer reference accent treatment remains. |
| Typography | 17/20 | Clear serif brand, session title and greeting. Secondary navigation, conversation metadata and some controls read smaller than the target. |
| Controls and icons | 22/25 | One search field, separate Clear, compact Scope and one Notes toolbar at full size. Scope proportions and the placement of composer controls differ from the reference. |
| Spacing | 12/15 | Pane gutters and toolbar baselines align. Quick actions and sidebar items are tighter than the target and Notes actions stack more than necessary at narrow width. |

Both candidate scores are below 90. The visual gate and owner approval remain
open. Offscreen Qt scaling captures at 125%, 150% and 200% are saved from the
preceding candidate. Native monitor scaling, recording, translated labels and
the full state matrix remain open.

## Reproduce

Use the existing Chronicle Python environment. The fixture uses in-memory
storage and audio is mocked at import. Running the command again starts a fresh
Python/Qt process. The capture first opens and then closes and reopens the main
window before photographing narrow and draft states.

```bash
CHRONICLE_PYTHON=/home/moncho/work/app-projects/chronicle/.venv312/bin/python \
BU255_MODE=light BU255_CAPTURE=/tmp/bu255-light \
bash docs/design/validation/BU255/capture.sh -q tests/test_bu255.py tests/test_bu252.py
```

Repeat with `BU255_MODE=dark`, or set `QT_SCALE_FACTOR` to `1.25`, `1.5` or
`2` for offscreen scaling. Linux x86-64, Qt 6.6.0, DPR 1.0 for the scored
captures, system sans with editorial serif brand, fixture-default text scaling.
The enlarged text fixture also increases the Notes editor setting to 18 pt.

## Contrast and behavior

Measured semantic color pairs in the two themes. Ratios below are Light/Dark.
Body on canvas 14.74/14.05, secondary on canvas 8.50/10.17, primary text on
fill 9.72/9.73, teal accent on Chat strip 7.91/7.35, teal accent on Notes
strip 8.18/7.29, focus on canvas 6.14/8.51. Decorative edges were excluded.

The focused search regression covers typing and completion selection, the
selected session date, Clear returning to Any session and retention of unsent
text. BU252 checks scope and dock behavior. The BU254 fixture checks overview
expansion, focus and draft return and shared narrow controls. The unmocked
full pytest command timed out at 35 seconds before reporting results.

The latest Light, fresh Light process and Dark focused runs each passed seven
tests with one opt-in BU254 screenshot test skipped. An earlier combined Light
capture run also enabled the BU254 screenshot fixture and passed all eight.
The wider mocked-audio run reported failures while still running. Its results
have not been compared with a clean baseline. On the narrow enlarged-text
capture, a wrapped draft can extend past the visible composer. The text
remains in the scrollable editor.

## Owner feedback on the full Chat view

Capped the centered composer at 600 logical pixels and increased sidebar
navigation and footer icon sizes, labels and conversation titles. The
[full Chat](captures/owner-full-chat.png) and [split](captures/owner-sidebar-split.png)
captures show this revision. Seven focused tests passed with one optional
capture skipped. The prior visual score applies to the earlier captures.

## Owner feedback on Sessions and overview buttons

Expanded the presentation scope to cover the buttons identified in the
owner's Sessions and overview screenshots. Sessions controls and overview
Summary actions and View all use transparent idle backgrounds with rounded
hover and focus states. Ask uses a compact teal pill. Captured
[Light Sessions](captures/blended-light-sessions.png),
[Light overview](captures/blended-light-overview.png),
[Dark Sessions](captures/blended-dark-sessions.png), and
[Dark overview](captures/blended-dark-overview.png).

## Focused session views

Applied the same transparent action styling to the focused Summary,
Transcript, Notes, and Documents views and the conversation history Close
button. The overview and focused Summary share one Summary actions button
builder. Three focused tests passed in each theme. See
[Light Summary](captures/focused-light-summary.png) and
[Dark Transcript](captures/focused-dark-transcript.png).
