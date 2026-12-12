# Companion window — initial selected-theme study

Owner requested the companion after approving the refined overview and compact
history list. Three 420 × 760 static views share one live lecture fixture. Recording-view design is approved (2026-12-12); these are design studies only, not the running app or a new BU claim.

- `companion-notes.png`: default Notes, saved status, inline heading/body/emphasis,
  a study reminder and existing Enhance action.
- `companion-transcript.png`: compact speaker passages with live-following status.
- `companion-chat.png`: an existing auto-answer labelled Heard in lecture, answer,
  transcript source and follow-up composer.
- `companion-views.png`: full-size three-view board (1324 × 820).

Common shell: Stop + elapsed time top left, Home, pin and native minimize/close;
prominent session title with date and local status; one content view at a time;
compact Notes/Transcript/Chat icon switch; unread badge; quiet bottom Ask this session input. Sending
from any view switches to Chat. No model pickers, settings, main-window sidebar,
splitting or unsupported playback controls in this narrow shell. Start replaces Stop
when idle/stopped according to existing behaviour. This image shows recording only.

The styling uses the approved blue/olive/beige palette, bold sans-serif headings and
selected italics, white reading sections, soft borders and minimal elevation.
Owner refinement: compact three-icon switch like `reference-compact-switch.png`,
with tooltips/accessibility names and keyboard navigation required in implementation.
Owner correction supersedes full-view tinting: colour only the top content toolbar,
using #ECEEDF for Notes, #D9C4B0 for Transcript and #BBDCE5 for Chat. Reading areas
remain white; answers use neutral text with no coloured answer blocks. Switch width
is reduced from 156 to 110 px, with a dark selected icon and short underline. View identity remains understandable through selected
icon state/accessibility labels, not colour alone.

Owner removed the redundant Add document button and sample CS 451 course/folder
chip. The existing composer + is the sole attachment entry. BU251 remains Pending
on roadmap/index: reuse session document ingestion via bridge, bind imports to the
captured session ID, keep extraction off the UI thread and preserve existing privacy
behaviour. It is deliberately shown in the design without claiming runtime support.
The existing save/recording/chat behaviour is preserved; final runtime widgets must
retain existing shortcuts, tooltips, accessibility labels and scalable text.

Reproduce:

```sh
QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/theme/companion/render_companion.py
```

Generated and visually inspected at actual size. Three individual dimensions checked
at 420 × 760, comparison at 1324 × 820. No runtime code changed or application tests
required for these static studies. Implementation belongs to BU241, with approved recording-view styling; idle/stopped/loading/error states and Dark
still to follow.

Latest icon direction: solid Home/pin/document/list/chat glyphs and heavier rounded
strokes for plus/send/window controls, without individual button backgrounds. The
110 px view-switch area remains compact; dark selected icon + underline communicate
selection. Invisible accessible hit areas, tooltips and focus rings remain required.
Home retains its accessible name and open-main action.

Owner approval (2026-12-12): “good log.” approves the latest three recording views
and solid/heavier background-free icon direction shown in `companion-views.png`.
Preserve header-only view colours, neutral answers, narrow switch/underline, no
separate document button or course chip. BU241 implementation remains future work.
