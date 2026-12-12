# BU239 — Chat home selection

Status: Done (2026-12-12). Owner selected A with D’s top-left switch; subsequent Scope, overview and companion approvals are preserved. Remaining decisions were delegated to coordinator/workers. BU240’s theme dependency is cleared.

Final contract: [semantic-theme.md](semantic-theme.md), [tokens.json](tokens.json), [contrast evidence](contrast.md). Chosen Dark home, single/split chat and three companion views are `*-dark.png`; reproduce with `render_theme.py`. Historical progress notes below describe earlier gates, superseded by this completion.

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

## Owner direction and revised previews (2026-12-12)

Owner: “option 1 makes more sense” with the switch “in the left panel on top like option D”.
This selects A's visual direction with D's switch placement. The new previews retain
A's 252 px sidebar and centred home content, adding the switch below the brand and
keeping New chat and conversation search immediately below it.

- `selected-home.png`: revised home.
- `selected-session.png`: illustrative completed-session overview with session chats first.
- `selected-chat.png`: a started session-scoped chat, readable answer, source links and bottom composer.

Reproduce with:

```sh
QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/theme/render_selected.py
```

The session/chat screens use fictional example content to assess theme continuity.
The overview is a contextual study, not a BU240 layout approval. No BU240 or runtime
implementation is started. Chat is active after sending; its session scope stays visible
in the composer and the session link returns to the overview. Opening focused Notes,
Transcript, Documents or Summary will hide the overview composer (later BU245).

All three revised previews were rendered and visually inspected at 1440 × 960.

## Started chat: tabs and equal split (2026-12-12)

Owner requested browser/VS Code-style tabs for Chat, Notes and Transcript, with
internal drag-and-drop redistribution. Two new 1440 × 960 static previews:

- `chat-tabs-single.png`: one full-width pane, Chat active, Notes/Transcript inactive.
- `chat-tabs-split.png`: equal panes in the content area (sidebar and panel gutter excluded),
  Chat/Notes tab group left and Transcript active right. Same chat content in both.

The six-dot grips communicate draggable tabs. The active tab joins the white pane;
inactive tabs sit on the warm neutral strip. The split divider has a resize grip.
Cited transcript passages are highlighted in the illustrative split state.

Proposed interaction, consistent with BU243: drag a tab to a left/right drop zone to
split, preview placement before drop, resize with the divider, drag back to the top
strip to merge, Escape to cancel. Limit to two panes, including Notes + Transcript.
The composer belongs only to Chat. Notes and Transcript share the selected session;
no session disables those tabs. Keyboard move/split/merge commands are required in
implementation. These static images show settled layouts, not functioning drag/drop.
No external browser windows, implementation or BU243 claim is introduced.

Reproduce:

```sh
QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/theme/render_tabs.py
```

Both images generated and visually reviewed at full size. Owner likes the tab presentation and requested two refinements: a smaller composer
and swapped heading hierarchy. Updated previews place **Chronicle API review** as
the prominent session heading and **Cache decisions** beneath as the chat name.
Composer height was reduced from 116 px to 88 px, keeping its bottom alignment and
controls. “Box” is interpreted as the message composer. Final Light/Dark token and
state work remains open.

## Scope, squared panels and deferred playback (2026-12-12)

Latest owner refinements are reflected in both `chat-tabs-*.png` images:
- Separate rectangular panes with a narrow neutral gutter and restrained 3–5 px corners.
- Compact bounded message sections and transcript passages, tighter text spacing.
- Subtle 74 px composer with a quiet surface, fine border and muted send control.
- Explicit **Scope: Chronicle API review** context control/header; chat name remains
  secondary below the prominent session title. The Chat workspace/tab is still the view.
- BU242 records **Scope: Any session** when no session is selected, with the matching
  cross-session query context and restoration/clearing checks.
- No audio playback controls. BU250 is a separate Pending later desktop BU, added to
  roadmap/index after the redesign. Timestamps in these previews navigate transcript
  text; they do not start audio playback. This supersedes the previous playback mockup.

Both revised images were generated and visually inspected. No runtime changes.

## Approval gate and remaining work

The A+D direction is selected; review refinements with the owner before marking BU239 Done.
Remaining: derive Light/Dark semantic tokens (type, spacing, colours, borders,
radii, shadows, motion), document loading/empty/error/focus/hover/pressed/disabled
states, check contrast, and present the chosen direction in Dark. These deliverables
remain pending; they must reflect the selected direction. BU240 remains blocked until
explicit approval and the BU239 deliverables are complete.

## Compact Scope toolbar (2026-12-12)

Owner found the upper Scope area oversized and misaligned. Both tabbed views now
use a single 48 px neutral toolbar, aligned to the panes' 24 px content inset, with
Scope label, selected value and chevron on one baseline. Removed the large white
header area and moved panes 24 px upward. Local workspace status shares the row.
Three owner-requested early session overview proposals live in `../overview/`;
BU239 final theme checks and BU240 approval are still pending.

Scope area approval (2026-12-12): owner explicitly approved the compact Scope toolbar.
Preserve its alignment and dimensions. This does not close remaining theme token/state/Dark work.

## Completed design gate (2026-12-12)

All requested tokens/states, contrast evidence and chosen Dark references are complete under the owner’s delegation. Six Dark renders inspected at full size; no runtime changes. See semantic-theme.md for exact values, limitations and implementation checks. Existing approved Light assets remain untouched.
