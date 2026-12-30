# Selected theme contract — BU239

Completed 2026-12-12. The owner explicitly selected A+D navigation, the compact
48 px Scope toolbar, overview A/history and companion recording views. Remaining
token, Dark and state choices below were delegated to the coordinator/workers in
the implementation request. They are worker decisions under that delegation,
not new owner visual approvals. BU239's design gate is complete; runtime work stays
in subsequent BUs. No application feature or setting is changed here.

## Semantic foundations

`tokens.json` is the canonical opaque sRGB Light/Dark colour table. Use semantic
roles in implementation, never choose a new literal for a widget. Canvas is the
reading surface; navigation is warm grey; surface is a quiet input/background;
hover and pressed identify interaction. Text is the main reading colour; secondary
and muted support metadata. The final Light secondary/muted values are darker
than some historical preview labels to pass contrast on the beige toolbar.
Dark retains warm neutrals and three restrained accent families. Colour is confined
to companion toolbars, agenda markers and small highlights; answers stay neutral.
Use text/secondary on blue/olive/beige; never use an accent as text on canvas.
`border` is decorative; `control_border` identifies otherwise ambiguous controls.
Action/on_action form an inverse pair. Error and success always accompany words/icons.
No opacity on text or controls: disabled uses its token and an unavailable indication.

| Foundation | Semantic values and rules |
|---|---|
| Family | System sans-serif (Segoe UI on Windows); DejaVu Sans in reproducible studies. No serif headings. |
| Type | Caption 11/16 px; metadata 12/18; control 13/20; body 14/21; reading 15/23; section 16/24; session heading 21/28; home greeting 25/34. 400 body, 500 control/emphasis, 600 heading. Italics only brief supporting phrases. |
| Spacing | 4 px base; 4, 8, 12, 16, 24, 32, 48. Reading inset 24; compact companion 18–20. Row 36–40; scope toolbar 48; companion switch width 110. |
| Sizes | Main reference 1440×960, sidebar 252; companion reference 420×760. Chat composer 74 high; home composer may remain 124 for cross-session starting controls. Equal split excludes sidebar and gutter. |
| Borders | 1 px decorative division; 1 px control_border for standalone inputs; 2 px focus outline with 2 px gap. Selected tabs additionally join pane/underline; colour never sole indication. |
| Radii | Pane/message 4; ordinary controls 8; home composer 16; circular send 17. Do not round every section into a card. |
| Elevation | Reading panes flat. Overlay only: Light black at 8% opacity, Dark black at 24%, offset 0/4, blur 16. Backdrop visually inactive; no interaction through modal. |
| Motion | Hover/press 100 ms; view change 150 ms ease-out; progress cycle 1000 ms. No geometry animation during reading. Respect reduced motion: immediate state changes, static progress label; no pulsing recording dot. |
| Accessibility | Label every icon, preserve Home open-main action and shortcuts. Minimum hit area 32×32, 40 where space permits; compact switch uses invisible hit areas. Text scales with system settings; layout wraps/scrolls rather than clips. |

## Interaction and content states (both themes)

| State | Appearance | Behaviour and accessible feedback |
|---|---|---|
| Default / idle | Neutral reading surface; composer placeholder in muted; labelled Start control | No recording dot/elapsed timer when idle; existing Start behaviour and selection preserved. No session uses Scope: Any session; Notes/Transcript unavailable with reason. |
| Stopped | Replace Stop with Start; retain transcript, notes and chat | Show “Session ended” and saved/processing status in text. Never clear content or infer deletion. |
| Hover | hover surface, unchanged text; tooltip on icon-only controls | No movement. Pointer and keyboard activation target the same action. |
| Pressed | pressed surface with text token | Restore on release/cancel; destructive actions still use existing confirmation. |
| Focus | focus 2 px outline and gap, visible around full hit area | Tab/Shift+Tab logical order, Enter/Space activates; Escape closes overlays/cancels tab drag. Focus returns to invoker. Tab redistribution needs keyboard equivalents in BU243. |
| Selected | text weight 500/600 plus underline or joined active tab | Expose selected state/name; companion toolbar tint alone is insufficient. |
| Disabled | disabled_text on surface, normal opacity; no hover/press | Expose disabled semantics and short reason. Empty send disabled; explanation available without requiring focus on disabled button. |
| Loading | Neutral placeholder lines, progress icon plus “Loading transcript…” / “Preparing answer…” | Keep navigation and existing reading available; background work only. Announce status politely once, not every frame. Cancel only where supported. No fake content or invented progress percentage. |
| Empty | “No conversations yet” / “No transcript yet” and one useful next action | Home keeps greeting/actions; companion Notes says “Start taking notes”; empty Chat offers “Ask this session”. Do not invent transcript text. |
| Error | error icon/text, “Couldn’t load transcript. Try again.” in neutral surface | Preserve typed draft and existing content; Retry next to message. AI errors identify unavailable provider/local connection without suggesting automatic cloud upload. Announce once; focus stays stable. |
| Recording | Stop + elapsed time + text status; toolbar view identity preserved | Distinguish recording from loading/error without colour alone. Notes saved status remains separate from recording status. |

Use approved compact scope, prominent session title and secondary chat title.
Companion has header-only olive Notes / beige Transcript / blue Chat; Dark uses
their corresponding semantic fills. No separate Add document button/course chip,
no coloured answer cards, no playback controls. Existing + is the future attachment
entry in BU251. These states specify presentation, not new runtime capabilities.

## Contrast and preview evidence

Reproduce from repository root with:

```sh
QT_QPA_PLATFORM=offscreen /home/moncho/work/app-projects/chronicle/.venv312/bin/python docs/design/uiux/theme/render_theme.py
```

`contrast.md` enumerates normal text against every supported surface, inverse action,
error/success text and control/focus boundaries, with WCAG sRGB ratios. All listed
pairings pass their stated threshold. Historical Light PNGs retain the owner's
approved artwork; implement the final accessible token values rather than sampling
older pixels. Decorative borders and agenda markers do not identify controls.

Chosen Dark references: `selected-home-dark.png`, `chat-tabs-single-dark.png`,
`chat-tabs-split-dark.png`, plus `companion/companion-{notes,transcript,chat}-dark.png`.
The renderer draws the existing Qt source geometry anew with documented semantic
mapping; it does not transform existing raster assets. Full-size inspections check
hierarchy, content clipping, scope alignment, neutral answers and toolbar-only tint.
Static previews cannot verify real keyboard navigation, screen readers, resizing,
Windows font fallback or reduced motion. Those manual checks belong to implementing
BUs, not unperformed owner checks recorded as complete here.

BU254 adds six `overview_*` surface roles for Overview cards in Light and
Dark. Editorial headings prefer Georgia, Liberation Serif, then DejaVu Serif.
Heading sizes are based on the current Qt font size. The rest of the
workspace uses the normal application typography.
