# Session overview — three initial layout proposals

Owner requested these proposals while refining BU239. These are early static studies
for BU240 using the selected Light theme; they do not complete BU239 or claim/complete
BU240. BU239's tokens, states and chosen Dark preview remain open. No layout approved.

All images: 1440 × 960, same fictional completed Chronicle API review session, same
properties/date/duration/folder/speakers, ready status, description editable through
Edit, two documents, summary/notes/transcript excerpts, two previous chats and a subtle
session-scoped new-chat composer. No audio playback controls.

| Proposal | Scan order and benefit | Tradeoff |
|---|---|---|
| A — Summary first | Summary gets the widest top reading area; Notes/Transcript below; properties, documents and history in a right rail | Reading the lower sources requires moving down, then across |
| B — Equal columns | Summary, Notes and Transcript have equal emphasis; properties span a short top row; documents/chats below | Narrow source previews wrap more, with less width for prose |
| C — Compact rows | Source labels align down the left; wider excerpts stack in a predictable order; supporting info stays in the right rail | Short excerpts give less long-form reading space than A |

Recommendation: C matches the owner's request for separate squared sections and
compact text. A suits a summary-first workflow; B suits comparing source types.

The compact Scope toolbar is 48 px high, without a separate white card. Its text
aligns at x=288 with pane content and the session overview's common left inset.
The split preview uses the same toolbar. Controls are vertically centred in one row.

Reproduce from repository root:

```sh
QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/theme/render_tabs.py
QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/overview/render_overviews.py
```

Validation: generated all three overviews, checked 1440 × 960 dimensions and inspected
full-size previews for matching content, alignment, wrapping, section hierarchy and
unsupported playback controls. No runtime changes, so application tests not run.

Remaining BU240 work after theme completion: owner selects/combines a layout, iterate,
demonstrate chosen layout with both a prepared event and a completed session, and
record explicit approval before implementation. Opening focused content hides the
overview composer; Back restores the same overview. These images show overview only.
