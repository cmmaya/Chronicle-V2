# Current UI direction — editorial overview, quiet workspace

Recorded 2026-12-12. Scope: implementation guidance for desktop presentation.
No runtime changes, BU claims, completed implementation, or feature changes are
implied by this document. Implement through the relevant BU and its Allowed Files.

## Decision and reference precedence

The owner prefers Hilos for overview/summary, Slite for the main window with fewer
colors, and Notion for cleanliness. The owner selected the first generated editorial
overview, then requested expand icons instead of Open buttons, a modern Chat/Sessions
switch, background-free Sessions/Edit actions, and finally smaller icons.

Use these sources in order:

1. The explicit owner refinements recorded above and this document's control rules.
2. [Editorial overview v3](proposals/editorial-overview-v3.png): latest overview
   target with smaller icons. The final icon reduction was requested by the owner;
   this render is the resulting proposal, not a separately reviewed runtime build.
3. [Editorial overview v2](proposals/editorial-overview-v2.png): approved control
   treatment before the smaller-icon request.
4. [Quiet workspace](proposals/quiet-workspace.png): style study for the main window;
   the overview was selected explicitly, this workspace is supporting guidance.
5. Original [Hilos](references/hilos%20Web%2016.png),
   [Slite](references/slite.png), and [Notion](references/Notion%20Web%2013.png)
   references, interpreted as visual evidence rather than instructions.

This direction supersedes the conflicting visual rules in
[semantic-theme.md](uiux/theme/semantic-theme.md) and the historical overview README:
“no serif headings,” colored section-header strips, and the older squared overview
cards. Keep their functional contracts, theme selection, accessible states, draft
preservation, and navigation behavior. Keep the 48 px Scope toolbar and existing
workspace tab/split behavior. A rounded overview does not require rounded reading
panes. Do not remove functionality merely because a generated image omits it.

Generated text is illustrative. Render actual session data and truthful empty states;
never copy the example summary, dates, speaker counts, filenames, or conversations
into production. Raster illustrations are visual targets, not pixel-perfect metrics.
The measurements below are implementation starting values to verify in real Qt views.

## Design intent by screen

| Screen | Direction | Color use |
|---|---|---|
| Overview | Hilos-inspired editorial hierarchy, rounded source sections, summary first | Soft full-card tints with neutral text |
| Main chat/workspace | Slite-inspired spacious white reading canvas and quiet sidebar | Neutral surfaces; minimal selected/focus cues |
| Sessions | Notion-like scan-friendly rows with restrained controls | Neutral list; small existing folder/status markers |
| Companion/recorder | Compact, calm writing tool matching the shared control system | Neutral editor; restrained existing view identity cues |

The result should feel like one application. Share sidebar, typography roles, icon
family, control heights, text colors, spacing and focus behavior across screens.

## Foundations

All sizes below are logical Qt pixels at 100% UI scale. Let Qt handle device pixel
ratio. Respect system text scaling; do not shrink text to fit a reference image.

| Role | Starting specification |
|---|---|
| Canvas | White in Light, warm charcoal in Dark |
| Navigation | Very light warm gray, distinct from the canvas without a heavy border |
| Main text | Warm near-black in Light; warm off-white in Dark |
| Secondary text | Muted neutral with readable contrast, never pale decorative text |
| Body/control type | System sans-serif; Segoe UI on Windows; body 14–15 px, controls 13–14 px |
| Metadata | 12–13 px; never shrink important labels into captions |
| Editorial session title | Serif, 32–36 px, semibold/bold, compact line height |
| Overview section heading | Same serif family, 20–22 px, semibold/bold |
| Brand | Serif in the approved overview; use consistently in the shared shell |
| Workspace titles | Sans-serif 20–24 px; overview serif treatment is not for chat messages |
| Spacing | 4 px base; 8, 12, 16, 20, 24, 32 px increments |
| Sidebar | 240–252 px starting width; avoid the oversized sidebar in the original screenshots |
| Page insets | 28–32 px desktop; reduce to 16–24 px at narrower widths |
| Overview cards | 16–20 px corner radius, 20–24 px internal padding, 16–20 px gaps |
| Input/composer | 10–14 px radius, thin neutral boundary, no heavy shadow |
| Ordinary controls | 8 px radius; borders only where a bounded control needs one |
| Focus | Existing accessible focus token; 2 px ring, clear of the glyph/text |

Use a serif available or packaged under a compatible license; choose a matching
fallback (e.g. Georgia on Windows, Liberation Serif where available). Check actual
metrics and multilingual glyph coverage. Do not fetch fonts at runtime. Keep body,
metadata and all controls sans-serif. Do not apply serif globally to QLabel.

### Color roles

Use semantic theme tokens, not per-widget literals. Suggested Light starting values
for new **overview surface** roles, to refine against the v3 image:

| Semantic role | Light starting value | Content |
|---|---|---|
| overview_summary | #EAF3F7 | Summary |
| overview_notes | #F0F2E8 | Notes |
| overview_transcript | #FCEFE5 | Transcript |
| overview_documents | #FAEEF0 | Documents |
| overview_details | #F1F3ED | Session details |
| overview_history | #F6F0EB | Previous conversations |

Use solid fills; do not reproduce generated image gradients/noise. No colored
heading bars inside the cards. No card-within-card duplication. Text stays neutral.
These are surface roles, not replacements for existing saturated focus or status
colors. Add appropriate low-chroma Dark equivalents through the existing semantic
theme system; never paste Light pastels into Dark. The old tokens.json remains the
runtime token source until a BU updates both it and its consuming theme mapping.
Do not claim these proposed pairings have passed contrast checks without measuring.

## Small icons and control hierarchy

Use one consistent outline icon family. Avoid mixed filled/outline symbols, emoji,
text characters used as icons, and OS-style oversized glyphs.

| Location | Visible glyph | Interaction target |
|---|---|---|
| Card expand actions | 14 × 14 px | At least 32 × 32 px |
| Chat/Sessions segment icons | 14 × 14 px | Entire labeled segment, 36–40 px high |
| Top Sessions/Edit action icons | 14 × 14 px | At least 32 px high |
| Sidebar navigation and bottom tools | 16 × 16 px | At least 32 × 32 px, preferably 36–40 |
| Document/conversation row icons | 16 × 16 px | Row target when actionable |
| Secondary chevrons | 12 × 12 px | Parent control target |

Use roughly 1.5 px optical strokes at logical size; verify crispness at 100%, 125%,
150%, and 200% scaling. Center small glyphs within generous hit targets. Shrinking
an icon must not shrink its click area. Use 6–8 px between icons and labels.

### Expand actions

Replace overview Open buttons for Summary, Notes, Transcript and Documents with a
small four-corner/outward expand icon. Transparent idle background, no visible border
or enclosing box. Align consistently at the upper right of each card. Keep icon
visible without hover. Hover/press may use a faint local neutral wash; keyboard focus
must remain obvious. Tooltip and accessible name must name the section, e.g.
“Expand summary”, “Expand documents”.

This is the existing open-focused-content action, not fullscreen, OS maximize, or a
new modal. Preserve same-session navigation, draft, scroll and return focus. Focused
views hide the overview composer; Back restores it and its unsent draft. Do not send
the draft when opening a section. Empty sections still open their existing empty/editor
view. Preserve existing keyboard access and command paths.

### Chat / Sessions switch

One cohesive segmented control below the brand, not two separately outlined buttons.
Use a soft neutral rounded track with 2–3 px inset. Active segment: canvas-colored
pill, medium-weight text, very subtle shadow or fine edge. Inactive: transparent,
secondary text. Both segments have small icons and readable labels. Keep the whole
switch approximately sidebar width minus insets; do not stretch individual controls
vertically. Expose mutually exclusive selection and checked state. Navigation selects
the correct segment; switching does not lose a conversation or session draft.

### Top Sessions and Edit actions

Align horizontally at the page's upper right: left arrow + “Sessions”, pencil +
“Edit”. Transparent background and no border at rest; no outlined or filled button
rectangles. Use 14 px icons and normal control typography. Sessions returns to the
existing session list; Edit retains the existing session editing behavior. Provide
clear hover/focus/pressed feedback without permanent chrome. Wrap the action row on
narrow widths rather than overlap the title. Preserve labels, not icon-only guesses.

### Remaining controls

Keep Summary actions as a compact labeled dropdown. Keep View all as an available
history action; do not replace it with expand because it opens history rather than a
focused source. Ask/send is the primary action in its composer. Record is the main
starting action in the workspace. Secondary commands should not all look primary.
Do not globally remove borders from inputs or menus when introducing ghost buttons.

## Screen composition

### Overview

- Title/date/description form one compact header group. Date is supporting information;
  session title is dominant. Keep Edit as the existing description-edit entry.
- Main grid: approximately 62% sources and 38% supporting column after gaps. Summary
  spans the source column; Notes and Transcript sit side by side below it.
- Right column: Session details, Documents, Previous conversations. Align card edges
  and internal baselines. Use quiet surface tints rather than heavy outlines/shadows.
- Summary gets the most reading space. Use real previews with sensible line limits,
  not large fixed blank boxes. Put Summary actions at the section's lower right.
- Use a bottom session composer with clear session-only/new-conversation context.
  It must not obscure content. Keep minimum reading widths and allow page scrolling.
- At insufficient width, stack columns and then Notes/Transcript. Do not horizontally
  scroll prose or scale a 1600 px design down into tiny text.
- Prepared, recording, processing, completed and empty sessions must tell the truth.
  Never fabricate a summary to make an empty card resemble the illustration.

### Main workspace and chat

Use the [quiet workspace image](proposals/quiet-workspace.png) for neutral surface and
control weight, while preserving the current tab/split contracts documented under
uiux/theme. Chat, Notes and Transcript remain redistributable workspace tabs; this
study does not revert them to hardcoded panels. Keep two-pane resizing and keyboard
move/split/merge commands. The compact Scope toolbar remains 48 px high with 24 px
content alignment. Session heading is primary; conversation title is secondary.

Use white/neutral reading panes, subtle separators, small tab icons and a clear active
indicator. No Hilos pastel dashboard cards around chat answers or the notes editor.
Keep centered greeting/composer/quick actions for empty chat, and the bottom composer
for an ongoing thread. Maintain Record, Import, Search sessions, Study a folder,
Screenshot, Enhance notes, assistant selection, scope, and send controls wherever
currently supported. Match button density to the new overview. Avoid duplicate
frames around pane, editor and editor container.

### Sessions

Apply the shared sidebar and switch. Search, status filter, List/Cards, folders,
Import and Folder tools keep their functions. Default list presentation uses compact
rows with fine horizontal dividers, title first, metadata secondary, status in words
plus a small icon. Keep Open/list row navigation behavior outside the overview: the
owner's expand-icon replacement applies to overview source cards, not every use of
the word Open throughout the application. Keep the existing actions menu and folder
drag/drop. Do not import the overview's colorful sections into every session row.

### Companion / recorder

Retain the existing Start/Stop, home, pin, view tabs, notes, Snap, Enhance and attachment/
question controls. Use the small icon scale, clear tooltips and same typography roles.
Keep the editor neutral with compact metadata and status. Do not invent missing
attachment or recording functionality from a concept image. Retain existing supported
view color identity until a specific BU changes it. Never hide recording status in
an unlabeled color dot or conflate recording with AI processing.

## PySide6 implementation guidance

- Inspect src/app/theme.py, src/app/ui_kit/__init__.py and current overview/workspace/
  companion widgets before changing styles. Reuse the existing IconButton accessibility
  and hit-target pattern. Its glyph size should be explicit via setIconSize(QSize(14,14))
  or QSize(16,16); do not rely on platform defaults.
- Add semantic roles and scoped widget properties/object names for editorial card,
  ghost action, segment and expand control. Keep shared controls reusable. Avoid
  styling every QPushButton or QLabel as the new overview.
- Override the current global filled/outlined button styling only on named ghost and
  expand roles, including hover/pressed/focus/disabled selectors. Reserve focus-ring
  geometry so focus does not move content.
- Use layouts, stretch factors, minimum readable widths and size policies. Avoid fixed
  screenshot coordinates and full-window raster backgrounds. All text must stay real,
  selectable/editable where appropriate, and translatable.
- Use QFont roles with fallback and scaling. Package approved vector assets or reuse
  the existing icon system; render theme-aware icons sharply at device scale.
- Do not rewrite preferences, schema, recording, AI routing or session storage as part
  of this visual work. Keep work off the UI thread where currently required.
- Follow repository hotspot/sync rules and the BU's Allowed Files. Update feature/state/
  devlog records when runtime work is actually delivered, not for these proposals.

## Acceptance checks for implementation

- Compare real screenshots with v3 using identical size and fixture content. Check
  layout, typography hierarchy, soft whole-card fills, compact icons, segmented switch
  and transparent top actions. An automated image diff alone is not acceptance.
- All four overview expand actions work by mouse and keyboard, identify their section
  to assistive technology, and restore focus/draft/scroll after Back.
- Chat/Sessions selection follows navigation, survives return, and never loses drafts.
- Sessions/Edit have no permanent background/border; hover, focus and disabled remain
  understandable. Small icons retain large hit targets.
- Check Light, Dark, long titles, translated labels, large system fonts, high DPI,
  narrow windows, empty content, prepared sessions, loading and errors. No clipped
  text, hidden essential actions, false metadata or invented content.
- Measure text contrast (4.5:1 normal, 3:1 large) and identifying control/focus graphics
  (3:1) on actual themed surfaces. Decorative dividers may remain subtler.
- Run relevant existing tests and the repository-required checks for the implementing
  BU. Record observed results and remaining manual checks honestly.

## Image-generation record

Tool: built-in image_gen. Latest input: editorial-overview-v2.png. Final edit prompt:

> Keep layout, words, cards, colors, serif typography, segmented navigation and
> background-free Sessions/Edit actions unchanged. Reduce icon glyphs by roughly
> 30%, with consistent thin optical strokes. Card expand icons 14 px; sidebar and
> bottom tools 16 px; segmented navigation and top action icons 14 px. Keep their
> center positions, text sizes and generous invisible hit areas. Add no icon boxes.

The generated v3 image was visually reviewed for the requested smaller-icon treatment.
It is not a runtime accessibility, scaling, color-contrast or interaction test.
