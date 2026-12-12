# BU239 — Chat home selection

Status: four initial Light previews ready for owner selection. No direction approved.
BU239 remains In Progress (Lane Solo); BU240 stays blocked.

All four images are 1440 × 960 with identical fixture content: Moncho's greeting,
four conversations grouped into Today/Yesterday, All sessions composer scope,
Local AI, four quick actions and the same three agenda events on December 12, 2026.
This is fictional developer/student data, not a connection to a real calendar.
The composer is above the viewport midpoint in every option. No application code changed.

| Option | Direction | Benefit | Tradeoff |
|---|---|---|---|
| A | Balanced sidebar | Familiar labelled navigation, readable history, centred composer and quiet agenda below | Uses more horizontal room than a rail; agenda sits farther from navigation |
| B | Compact rail | Separates workspace tools from history and gives the main canvas more room | Icons need tooltips/accessibility labels in implementation; narrow history wraps titles |
| C | Agenda on the right | Upcoming sessions remain visible beside the chat starting point | Less width for composing; three columns need a smaller-window adaptation |
| D | Workspace navigation | Chat/Sessions sit with the workspace; left-aligned actions and wider composer support longer prompts | Sidebar is wider; composer has a longer reading line |

Recommendation: A as the starting point for clarity and compact history. C is useful
if seeing the day's sessions while asking questions matters most. The owner can combine
parts (for example A's sidebar with C's agenda).

## References reviewed

- `UI references/notion.png`: compact sans-serif hierarchy, quiet surfaces, scoped composer.
- `UI references/downchatbox`: above-centre greeting/composer grouping and quick actions.
- `UI references/chatgpt.png`: workspace navigation, distinct history and main canvas.
- `UI references/Todoist.png`: warm sidebar, compact rows, restrained selection.
- `UI references/Unify.png`: whitespace, clear composer hierarchy; no gradients copied.

Mostly white canvas, beige-tinted grey navigation, thin borders, dark text and sparse
blue/beige/olive agenda markers. No heavy shadows or decorative imagery. DejaVu Sans
is used for reproducibility in this Linux environment; final type tokens follow selection.

## Reproduce and review

Run from repository root:

```sh
QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/theme/render_previews.py
```

The generator uses PySide6 only, imports no Chronicle application modules and writes
only the four option PNGs next to itself. Each preview was inspected at full size
for clipping, readable titles, composer position and matching fixture content.
Static images do not demonstrate keyboard interactions or responsive layout.

## Approval gate and remaining work

Ask the owner to choose A/B/C/D or combine specific parts, iterate, and record the exact
approval here before marking BU239 Done. Do not infer approval from a recommendation.
After selection: derive Light/Dark semantic tokens (type, spacing, colours, borders,
radii, shadows, motion), document loading/empty/error/focus/hover/pressed/disabled
states, check contrast, and present the chosen direction in Dark. These deliverables
remain pending; they must reflect the selected direction. BU240 remains blocked until
explicit approval and the BU239 deliverables are complete.
