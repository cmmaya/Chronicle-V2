# Devlog

Older entries (before 2026-12-12, BU240): docs/archive_devlog.md.

## 2026-12-12 — BU240: complete session overview static design

- Isolated clone `/tmp/chronicle-uiux-BU240`; verified BU239 Done at origin `9aaee7a`,
  then pushed claim `b9f4779`. Preserved explicit approval of latest A and compact
  list-only history. Remaining prepared/focused details are delegated worker decisions.
- Added reproducible prepared-event fixture and Summary/Notes/Transcript/Documents
  focused views without composer; Back destination matches completed A pixel for pixel.
  Regenerated and retained all eleven overview PNGs; inspected new states and selected
  completed/modal renders at full size. README records tradeoffs, semantics and limits.
- Validation: all render commands passed, eleven image dimensions 1440×960 passed,
  completed/Back QImage equality passed. Required shared-environment `python -m pytest`
  attempted with `timeout 45s`; exit 124, no output, no result/collection total available.
  No unbounded retry and no claim of a passing application suite. No runtime changes.
- Updated spec/DoD, index and current state. features.md unchanged (no feature change,
  outside Allowed Files). BU241 unblocked but not started. No BU240 owner check/blocker;
  real Back draft/scroll/focus, modal blocking, scaling and accessibility remain BU245
  implementation checks. No new owner approval is invented.


## Coordination checkpoint — 2026-12-12, worker usage limit
- BU239 completed/pushed `9aaee7a`; BU240 claim `b9f4779`, completion `b7b9707`.
- BU241 claim `e3a0a09` is pushed; implementation remains **In Progress**, not complete.
- Worker chat `01a26968-a083-7070-8fa2-7a80b8b1ced9` stopped with an account usage-limit error. No duplicate worker should claim BU241.
- Uncommitted implementation is preserved in `/tmp/chronicle-uiux-BU241`; tracked patch backup `/tmp/chronicle-bu241-interrupted.patch`, new-file backup `/tmp/chronicle-bu241-new-files.tar.gz`. Main checkout owner changes untouched.
- Changes cover theme mapping, semantic tokens/ui_kit, General theme controls and companion styling/accessibility. Review and finish before marking Done; no runtime dependent started.
- Latest worker validation `/tmp/bu241-verified2.log`: 115 passed. Coordinator separately reran `tests/test_bu241.py` : **22 passed in 1.80s**. Temporary headless configuration `/tmp/chronicle-bu241-alsa.conf`: `pcm.!default { type null }`, `ctl.!default { type hw card 999 }`; use `ALSA_CONFIG_PATH` and `QT_QPA_PLATFORM=offscreen` to avoid PortAudio discovery stalls.
- Baseline unchanged BU240 suite log `/tmp/bu241-baseline-full.log`: 1687 passed, 5 skipped, 6 failed, 2 collection errors, 43 subtests. Failures concern single-instance/socket permissions and Calendar OAuth socket permissions; errors require populated local database and PulseAudio. Modified suite crashed in Qt garbage collection; attribution/comparison remains unfinished. Do not claim full-suite pass.
- Resume BU241 worker after usage becomes available; review diff, finish legacy native styling and baseline comparison, rerun targeted/full validation, render/inspect both modes, update BU/index/features/current state/devlog and push small commits. Then create BU242 independent chat, followed serially by BU243, BU244, BU245, BU246, BU248, BU249 (shared-file serialization). BU247 remains blocked on real OAuth/provider setup. Skip BU229/230, BU250/251 and archived cloud/mobile.
- Two-hour continuation heartbeat `5a09025e-0155-4d68-a603-ac4a6e193d61` deleted because account usage requires external availability; no automatic continuation is currently scheduled. Real Windows/hardware owner checks remain pending.


## 2026-12-12 — BU241: semantic desktop modes and companion system

- Verified BU239 `9aaee7a` and BU240 `b7b9707`; claim `e3a0a09`, coordinator
  interruption checkpoint `7a8b684`, implementation `1175b8f`. Used isolated clone
  `/tmp/chronicle-uiux-BU241`; main checkout preferences/.venv untouched.
- Packaged exact semantic Light/Dark tokens; added reusable Qt toolbar/icon button,
  palette and legacy classic/native-grey mapping, including progress/speaker roles.
  General replaces Appearance with Light/Dark/Follow system and existing restart
  flow; old names map read-only (Classic → Light; Synthwave/Corporate → Dark).
  Follow system resolves each launch; Reduce motion covers controls/progress/flashes.
- Restyled companion with header-only accents and neutral reading/answers, solid
  icons, 110 px underlined switch, accessible names/unread state and arrow keys,
  F2 rename and scalable notes. Retained Home/pin/native controls, recording,
  notes/Enhance/live answers. Fixed queued stopped-notes callback replacing the
  retained title/Chat with inconsistent view identity. No BU250/BU251 behaviour.
- Validation: 27 BU241 tests passed; 120 focused companion/Settings tests passed.
  Both-mode renderer passed and sixteen 420×760 actual Qt states were inspected,
  including completed answers/citations, empty/loading/error and stopped Chat.
  Evidence/reproduction: `assets/themes/bu241-renders/README.md`.
- `python -m pytest -q` reached 2 existing collection errors. Final full run with
  `--continue-on-collection-errors` completed (104.98 s, exit 1): 1702 passed,
  18 failed, 5 skipped, 2 errors, 43 subtests. Unchanged BU240 baseline: 1687 passed,
  6 failed, 5 skipped, 2 errors, 43 subtests. Six socket/Calendar permission failures
  and local-database/PulseAudio collection errors pre-exist; 12 additional assertions
  require intentionally replaced Appearance/themes/pixel visuals. They are listed
  in BU241, not silently hidden or called pre-existing. Historical test files are
  outside Allowed Files; new tests cover the replacement contracts.
- Import-time diagnostics traced silent collection stalls to PortAudio device
  discovery. Temporary null ALSA process configuration enabled meaningful execution;
  no production audio config changed. Intermediate Qt-GC crashes were not proven
  attributable; final baseline/modified full runs completed without crashing. No
  aborted/timeout attempt was called a pass.
- Status: Done (owner check pending). Owner still checks real Windows Light/Dark/
  system restarts, scaling/fonts, screen-reader/focus/keyboard/native snap/pin/Home,
  and a live session's notes/save/Enhance/transcript/auto-answers/ask/stop/reopen.
  Remaining design choices were delegated, not new owner approvals. No next BU
  started. Full evidence and exact limitations are recorded in BU241.


## 2026-12-12 — BU242 Chat home and workspace navigation

- Verified BU241 remote completion `b8097c2` / runtime `1175b8f` before claim
  `47b4ac7`; implemented `c803efb`, polished/evidenced `06c89f0` in isolated
  `/tmp/chronicle-uiux-BU242`. Main owner preferences/environment left untouched.
- Added A+D Chat/Sessions switch with retained widgets, above-center editable home
  greeting, 124 px home composer and compact quick actions. Semantic main surfaces
  and existing sans-serif icons now match Light/Dark; compact 48 px Scope explicitly
  says Any session. General has explanatory name/greeting controls.
- Saved chat scope, draft, reading/split restoration; all conversations selected-first;
  independent session browsing and visible recording identity/elapsed status.
  No explorer drag/drop, docking, overview, agenda/provider, playback or attachment
  work. Remaining design choices delegated, not new owner visual approvals.
- Targeted 92 passed/1 render skip; BU242 alone 6 passed/1 skip. Explicit mode runs
  pass seven tests each. Ten real Qt captures committed under allowed workspace
  validation subtree, inspected in both modes. Rejected stale navy/neon temporary
  Light images caused by overlapping earlier full run; explicit render gating and
  startup-order reproduction prevent replacement by ordinary suite runs.
- Full final: 1708 passed, 18 failed, 6 skipped, 2 collection errors, 43 subtests,
  59.56 s. Same six environment/socket and twelve superseded theme assertion
  identities as BU241; database/PulseAudio errors unchanged. `/tmp/bu242-full-final.log`.
  No full-suite pass claimed. Prior pre-polish full run also completed, same failures.
- Coordinator's narrow-answer observation reproduced on untouched BU241: 174 px
  plain bubble in 1150 px pane. Existing Maximum size policy / 720 px ceiling;
  documented for BU243's rectangular reading panes, without prematurely docking.
- Done (owner check pending): real Windows Light/Dark scaling, keyboard/screen reader,
  collapsed sidebar, greeting persistence and home/chat/Sessions round trips during
  real companion recording. Full evidence and exact scope steps in BU242.


## 2026-12-12 — BU243 Dock Chat, Notes and Transcript

- Verified remote BU242 `cd39981` before claim `3a64dba`; implemented `16b00e3`
  in isolated `/tmp/chronicle-uiux-BU243`. Never edited/stashed/restored the owner
  checkout. No other BU, explorer/overview, playback or attachments implemented.
- Added two retained reading panes with browser-style tabs, all view pairs,
  equal/compact left/right native drop targets, pre-drop preview, Escape rollback
  and top merge. Accessible tab/menu keyboard alternatives and direct divider
  resizing. Clearing session disables Notes/Transcript, shows Any session Chat,
  remembers split for reselection; chat/navigation keep draft/scroll/scope/layout.
- Kept Scope at 48 px, removed duplicate pinned-name display/clipped selector,
  added prominent session heading above secondary chat title. Pane-derived text
  widths address inherited short answers within allowed window/workspace files.
  Neutral Light/Dark Transcript, rectangular question sections, selected-tab
  underline/weight/join and focus. No disallowed pixel_widgets changes.
- Independent browsing Notes editor; same-session peers mirror text and use one
  serial database queue to prevent stale saves. Existing Notes font/timestamp
  controls apply to both; General's Workspace layout card explains arranging tabs.
- Targeted 54 passed/2 render skips; BU243 pre-commit 9 passed/1 skip. Explicit
  Light/Dark startup-order runs each 10 passed; twelve actual 1440×960 captures
  inspected and committed in allowed workspace validation subtree. Corrected early
  black/narrow Transcript and missing tab indication before accepting evidence.
- Final full: 1717 passed, 18 failed, 7 skipped, 2 collection errors, 43 subtests,
  62.75 s, exit 1. Same identities as BU242 (6 socket/environment, 12 superseded
  theme/Appearance assertions; existing database/PulseAudio collection errors).
  First investigation run exposed two style checks outside the dock and an
  asynchronous fixed-delay test: scoped presentation to actual DockWorkspace and
  waited on Notes database queues; final run has no new failures.
- Reproduction, captures, logs and owner checklist:
  `src/app/workspace/validation/BU243.md`. Done (owner check pending): Windows
  scaling/fonts, actual drag to both edges/inward/top, Escape/tab/menu/focus and
  screen readers, clear/reselect/navigation restoration, and real microphone/system
  recording with independent session browsing and Notes save/Enhance/Undo/restart.
  Delegated design decisions are not unperformed owner/hardware validation.


## BU244 — Sessions explorer and search (2026-12-12)

- Verified remote BU242 completion `cd39981`, BU243 completion `36e3225` and
  runtime `16b00e3`; claimed `946c56d` in isolated `/tmp/chronicle-uiux-BU244`.
  Implemented/pushed `0c02cd8`, followed by `e4e3345` for an owned scroll timer.
  Main owner checkout was not edited. Only this BU's Allowed Files changed.
- Replaced the temporary workspace list with a retained List/Cards explorer and
  shared folder sidebar. All includes unfiled sessions; no Unfiled sidebar row.
  Name, Transcribed/Summarized and tag filters combine; actual active/paused
  recording pins only after matching, followed by descending date/id. Content
  search remains global and opening a transcript hit exposes the proper pane.
- Preserved processing/import workflows and progress, session actions, folder
  organisation/drag/drop, tags, retention pin/Text only, exports/study/action
  items. General exposes Sessions layout with its explanation. Default list
  rows are 96 px, with larger text/processing room; cards remain at least 224 px.
- Ordinary Chat/Sessions switching retains browsing state and the live dock,
  conversation draft/scope/reading/split. Explicit opening marks a reset boundary:
  next Sessions entry clears folder/name/status/tag/selection/scroll, keeps
  layout. BU245 will replace the existing scoped destination with its approved
  overview. No BU245/246, playback, attachments, cloud/mobile or other BU started.
- Twelve actual-widget 1440 × 960 Light/Dark captures were regenerated with theme
  activation before widget imports and inspected. Neutral Light/Dark reading,
  readable selected/filtered/empty states, compact rows, no doubled borders or
  folder horizontal scrollbar, accurate fixture recording and stopped status.
  Final evidence and reproduction: `src/app/workspace/validation/BU244.md`.
- Light/Dark focused integration runs: 41 passed/2 render skips each. Final
  default focused run including BU233: 44 passed/3 skips. Final full command
  `python -m pytest --continue-on-collection-errors -q` under the documented
  offscreen/null-ALSA/plugin-disabled environment: 1728 passed, 18 failed,
  8 skipped, 2 collection errors, 43 subtests, 67.91 s, exit 1. Failure/error
  identity set exactly matches BU243: six environment/socket failures, twelve
  superseded theme/Appearance/pixel assertions, existing database/PulseAudio
  collection errors. Existing null-device recording numerical warnings remain.
- The initial pre-tag-preservation full run completed (1727 passed; same failing
  identities). A subsequent run crashed at BU233 `app.processEvents()` before
  BU244 tests; preserved its log. BU233 + BU244 alone passed 15/1 skip. Replaced
  an unowned deferred scroll callback with an explorer-owned single-shot timer;
  focused checks and the final full retry completed without crash. This does
  not establish attribution or claim every historical Qt GC issue is solved.
- Done (owner check pending). Exact Windows scaling/focus/screen-reader/keyboard,
  real imports/folder drag/drop, reset/retain navigation and concurrent real
  microphone/system recording checks are in the evidence document. Delegated
  design choices are implemented, not claimed as unperformed owner validation.

## 2026-12-12 — BU245 · Session overview and focused views

- Sessions opens the approved overview A with local description editing and four
  focused views. The overview retains its composer, draft and reading position.
  The focused Notes view uses the existing editor and autosave.
- Scoped questions start new chats. Saved history rows resume existing chats.
  The compact dialog supports keyboard entry, traps focus and scrolls long lists.
- Schema 17 preserves existing sessions and defaults the description to empty.
  Light and Dark Qt captures, full-suite limitations and pending Windows owner
  checks are documented in `src/app/workspace/validation/BU245.md`.

## 2026-12-12 — BU246 · Prepare calendar sessions and reuse on record

- Schema 18 stores a unique provider, account and occurrence key. Preparing an
  event opens its existing or newly created overview. Uploaded Documents and
  local edits stay with that session through restart, recording and retry.
- Both agenda and overview actions use the regular recording preferences.
  Attempting to start while another session is recording or paused leaves that
  capture alone. A startup exception restores the prepared session for retry.
- Fixture agenda actions create sessions only in response to Prepare or Start.
  Live providers and actual agenda retrieval are part of BU247. Desktop owner
  checks are listed in `docs/build_plan/BU246.md`.
- Targeted tests passed 3 and the related run passed 39 with 1 skip. Full
  headless pytest reported 1,742 passed, 20 failed, 9 skipped, 2 collection
  errors and 43 passing subtests. Failure and error IDs match the BU245
  baseline. Done (owner check pending).

## 2026-12-12 — BU248 · Simplify Settings and modal editing

- Settings groups recording and library choices by task. Preference edits
  apply together on Save, including live callbacks that formerly applied
  immediately. Retention preserves its preview and confirmation steps.
- Settings and the template editor dim the active view. Close, Escape and
  outside click share one flow for keeping, saving or discarding a draft.
  Help works on hover, with the keyboard and through the help buttons.
- Inspected Light and Dark renders. 31 targeted tests passed. Full headless
  pytest reported 1,729 passed, 45 failed, 9 skipped, 2 collection errors
  and 43 passing subtests. All BU246 failure and error IDs recur. The 25
  additional failures assert superseded Settings behavior or use fixtures
  without a draft. Native desktop checks remain open in
  `docs/build_plan/BU248.md`.

### BU248 follow-up triage

- Preserved answer-mode edits on selection changes, limited quiet AI discovery
  to local addresses and kept the layout menu above Settings.
- 35 targeted tests passed. Full pytest reported 1,733 passed, 45 failed,
  9 skipped and 2 collection errors. Its failure and error IDs matched the
  prior BU248 run. The BU spec lists all 25 additional failures by group.
  BU249 remains queued while the coordinator reviews the legacy test scope.


## 2026-12-12 — BU252 owner interface corrections
- Added shared button padding and selected states; themed session-search input
  and completion list, plus Start Session surface and controls.
- Chat retains its own pane. Notes/Transcript share a tabbed reading pane;
  drag its tabs to either side. Removed Layout menus and Settings layout action.
  Scope and old layout restoration retain Chat and widget contents.
- Settings uses native move/resize/maximize controls and sizes against the
  owner's active screen. Existing draft Save/Discard handling retained.
- Updated docking and Settings tests; added permanent-Chat and screen-fit checks.
  41 passed, 1 skipped (BU243/248/252/180/205) using an external sounddevice mock.
  Normal full-suite attempt times out during native PortAudio import; no full
  suite pass claimed. Compile and diff whitespace checks pass.
- Light start card rendered and visually inspected. Native drag and multi-monitor
  scaling remain owner checks. Dirty owner environment/preferences preserved;
  no sync, commit or push performed from this copy.

## 2026-12-12 — BU251 companion documents / BU252 owner follow-up
Added shared composer + routed through CompanionBridge to the existing session
Documents picker and ingestion pipeline. Session is captured at invocation;
nonmodal import feedback leaves notes/chat responsive. Fixed Auto-answer checked
contrast using semantic foreground/background pairs. Startup resets to main
window/Chat and removed obsolete startup-window setting.
Validation: 24 focused tests passed with sounddevice mocked; broader BU223 run
40 passed/1 older Settings fixture missing draft. Normal full pytest timed out
at 20 seconds during native audio initialization. Offscreen light checked toggle
render inspected (/tmp/chronicle-button.png). Native PDF/recording and relaunch
checks remain owner checks. Preserved existing dirty checkout; no commits/push.

### 2026-12-12 — BU252 single-view follow-up
- Removed redundant Notes button beneath Scope.
- Restored top drop target for full-width Chat, Notes or Transcript; all tabs
  remain available in single view, and side drops restore split panes.
- Updated workspace guidance and regression expectations. Native desktop drag
  remains an owner check.

Follow-up validation: BU243/BU248/BU252: 26 passed, 1 skipped (offscreen Qt,
sounddevice mocked). Compile and diff whitespace checks pass. Normal targeted
pytest stalled in native audio initialization; no full-suite pass claimed.

## 2026-12-12 — BU252 scope follow-up / BU253 planning

Moved capture toggles below Scope, kept Current session and Any session as the
only choices, and removed the folder study shortcut. Added Pending BU253 for
explicit search across folders. Existing owner working-copy edits preserved.

## 2026-12-12 — BU254 planning: reference-matched UI refinement

Created Pending BU254 from the owner's selected editorial overview and smaller-icon
refinement. Registered dependencies, Allowed Files, implementation tasks, current
behavior precedence and a repeated real-widget screenshot gate: at least three
review rounds, two consecutive fresh final captures scoring >=90/100 with category
minimums, plus explicit owner high-similarity approval. Added an explicit-start hold
to honor “don't execute it yet.” No BU claim, runtime edits or test execution;
existing working-copy changes preserved. docs/features.md is unchanged because no
user-facing implementation was delivered.

## 2026-12-12 — BU254 editorial desktop checkpoint

Added semantic Light and Dark overview surfaces, serif headings, accessible
expand and ghost actions, shared Chat/Sessions selection, and smaller
companion icons. Recorded baseline and refinement captures. The visual gate
remains open at 84/100 and narrow split Chat still clips text. See
`docs/design/validation/BU254/README.md` for test and visual evidence.

## 2026-12-13 — BU254 ready for owner review

Fixed narrow split Chat, Notes toolbar and Sessions metadata clipping, and
contained the companion composer at minimum window size. Refined overview
proportions, typography and row glyphs. Two fresh offscreen captures passed
at 93/100. The evidence covers Light and Dark, responsive layouts and
companion states. Owner visual approval and native recording/display checks
remain outstanding.

## 2026-12-13 — BU255 planning: selected teal main workspace

Created Pending BU255 after checking numbering and inspecting the selected
`docs/design/proposals/workspace-teal-v1.png`. Defined workspace-only precedence,
rounded panes, restrained teal controls, blue/sage tab strips, consistent type scale,
one integrated search field plus ghost Clear, compact Scope/composer and one notes
utility row. Preserved BU254 editorial overview and BU252 scope/capture/docking.
Registered index/roadmap/current state with explicit-start hold. Required at least
three real-widget comparison/correction rounds, >=90/100 with each category >=80%,
two consecutive fresh final captures including reopen/restart, functional/draft/focus
regression checks and explicit owner high-similarity approval. Recorded ignored local
PNG and explicit inclusion for future authorized publication. Documentation only;
no claim, runtime edits, implementation tests, commit or push. Existing dirty app,
docs, environment and preferences work preserved; features unchanged until delivery.

## 2026-12-13 — BU250 local session audio playback

Added a player to the focused Transcript with Play/Pause, elapsed and total time,
seek, a speed selector and explicit transcript timestamp links. Reused the saved
WAV and Opus chunk mapping, including subsecond chunk starts, live chunk overlap
and gaps between recordings. Decoding, mixing and device writes run in a
cancellable worker. Capture has priority and the player uses the default system
output. Settings → Recording stores the default speed. No account, network, or
rewrite of saved audio is involved.

The focused sounddevice-mocked run passed 56 tests with two skips, including
BU253 folder search and BU254 layout. The Dark run passed 30 tests with one skip.
The full offscreen attempt timed out. With sounddevice mocked, full collection
encountered existing missing local database and PulseAudio errors. The broader
run excluding those files stalled after showing failures. BU250 records the
outstanding physical-device checks. The owner authorized starting while BU249
remains pending.

## 2026-12-13 — BU253 search across folders

- Added one shared folder selection to Search content and main/detached Chat
  Scope. The filter shows the selected names and clears to Any session. It is
  temporary, follows folder renames, and retains its restriction when a folder
  is deleted or empty.
- Scoped transcript, summary, and session-linked chat matches before display.
  Assistant retrieval merges and deduplicates folder results and uses fresh
  evidence for each scoped question. A selection with no sessions is handled locally.
- Kept keyword search on the existing background job queue. The new BU253
  cases exercise keyword and assistant isolation, multiple folders, rename
  and deletion, reused folder IDs, and both filter controls.
- Focused verification after sharing the selection between Search and Chat:
  29 passed, 1 skipped (BU119/253/254), and 25 passed, 1 skipped
  (BU250/252/253/254).
- Full offscreen pytest with a temporary ALSA null device reported 1,754
  passed, 54 failed, 10 skipped and two collection errors. The comparison
  against the pre-BU253 code with BU250 matched every baseline failure and
  collection error. The extra failure is BU243's assertion that Scope
  contains exactly two choices, which predates BU253's Choose folders entry.
- Owner desktop checks are in the BU253 spec.

## 2026-12-13 — BU253 final compatibility check

Updated BU243’s superseded two-choice Scope assertion to include BU253’s
explicit folder choice, retaining its current-session and audio-layout checks.
Added that narrow test maintenance to BU253’s Allowed Files. Combined BU243,
BU250, BU253 and BU254 verification passed 32 tests with 2 render skips using
offscreen Qt and a temporary ALSA null device. This resolves the additional
legacy assertion reported by BU253; the earlier full-suite baseline limitations
remain recorded above.

## 2026-12-13 — BU255 local integration after owner review

Applied the approved workspace, narrower composer, larger sidebar controls,
and blended Sessions and overview buttons to the checkout used by the desktop
launcher. Retained local preferences and environment changes. Owner approved
local use. BU255 remains In Progress while the formal screenshot and validation
checks remain open.


## BU256 — Bound OpenRouter request credit reservations (2026-12-13)

Fixed uncapped OpenRouter requests reserving the model's maximum output cost and
raising HTTP 402 despite a positive balance. The shared provider now supplies
4096 output tokens when omitted; explicit budgets and other services are preserved.
Added tests/test_bu256.py and adjusted BU185's OpenRouter request expectation.
Syntax and 10 direct payload checks passed. Focused/full pytest stalled without
results and were stopped. Live retry after restarting Chronicle remains pending.
Unrelated dirty-checkout work preserved; no pull/commit/push performed.

## 2026-12-13 — BU250 shared Transcript waveform player

Added the player to the docked main-window Transcript and reused the same
component in the expanded Transcript. Added audio-derived waveform seeking
with played progress, accessible keyboard controls, explicit timestamp play
markers and session identity. The worker samples long recordings with bounded
reads, cancels pending work on hide or session switch, and yields to active
capture. No waveform animation runs during loading.

The focused offscreen run with mocked audio passed 69 tests with three skips.
Inspected native Qt widget captures in Light and Dark for the single and narrow
split dock, the focused view at two widths, and ready, playing, loading,
missing-audio, text-only and unavailable-output states. The native full suite
timed out. The sounddevice-mocked full suite stopped at the existing local
database and PulseAudio collection errors. Real dual-track listening remains
an owner check in both destinations.

## 2026-12-13 — BU257 transcript repair specification

Created owner-requested BU257 for absent playback/waveform controls in main
Transcript and slow opening, global interaction/drag lag and a persistent selection
cursor. Requires launcher-version verification, both Transcript destinations,
real-widget evidence, measured performance and cursor/worker lifecycle checks.
BU250 follow-up 8fff9c6 must be inspected before new work. Planning only here;
implementation delegated to a separate GPT-6.2 Sol low-reasoning chat.


## 2026-12-13 — BU257 Transcript playback and responsiveness repair

Integrated BU250’s shared waveform player into the checkout used by the
desktop launcher. Merged the repair with the local BU255 styling and BU256
provider work. Saved transcript preparation runs on the job thread and both
views render bounded pages. Main-pane Find and download read the complete
transcript. The player avoids polling transport controls during loading and
refreshes only the position during playback; seek and tab presses end on
release, cancellation or loss of the gesture.

The 1,200-entry benchmark measured approximately 95 ms to open after the
repair, down from 9.1 seconds on the BU250 baseline. Actual Qt captures from
the launcher checkout show the player and transcript in Light and Dark.
Full and targeted results, reproducible timings and native owner checks are
in [validation](design/validation/BU257/README.md).

## 2026-12-13 — BU258 waveform navigation and continuous transcripts

The docked and expanded saved Transcript views use a shared continuous
reader. It lays out rich text near the viewport, while unloaded sections
keep their place in the scroll range. Explicit waveform and keyboard seeks
use the saved audio timeline to highlight the matching transcript chunk.
Paused seeking stays paused, and playback progress leaves the reading
position alone. Timestamp links, Find, speaker renaming and text copying
remain available.

All five BU258 tests passed with offscreen Qt and mocked sounddevice.
The combined BU258/257/250 run had 23 passes and three assertions tied
to the former pagination or timestamp widgets. Native full pytest timed
out. Mocked full pytest stopped at the existing local database and
PulseAudio collection errors. See the [Qt renders, benchmark and owner
checks](design/validation/BU258/README.md).


## 2026-12-13 — BU259: Compact chat bubbles and sent-time hover

Owner requested ChatGPT-like user messages using supplied screenshots as visual
references. Removed fixed-width expansion for short user messages, added rounded
borderless fills and content measurement with responsive wrapping, and reduced
chat turn spacing from 24 to 16 px. User message tooltips show local sent date and
time; history uses the existing database timestamp and unknown times are labelled
unavailable. No schema, provider, or preference changes.

Validation: BU259 + BU252 offscreen Qt tests: 6 passed with sounddevice mocked.
Reviewed light/dark renders. Normal focused run timed out in native audio startup;
full-suite collection with audio mocked stopped at `tests/test_summary.py:33`
(`exit(1)`, no transcripts). `git diff --check` passed. Native tooltip/appearance
owner check pending. Pre-existing dirty checkout preserved; no sync/commit/push.

## 2026-12-13 — BU260: Editorial chat typography and structured evidence styling

Scoped larger serif typography to Chat in non-pixel themes. Added a local,
opt-in transcript citation renderer for original built-in prompts, covering
desktop and companion streams and multiple citations, ranges and exact quotes.
Kept user message hover and raw saved answer text. Reopened messages render as
ordinary Markdown because the storage format has no mode provenance.

Integrated BU260, BU259 and BU252 Qt checks passed 23/23. Legacy fixture
failures in BU225 and BU150 and the full-suite collection blockers are recorded
with the four [Qt previews and owner checks](design/validation/BU260/README.md).

## 2026-12-13 — BU260: Round and center timestamp tags

Owner requested rounded timestamp bubbles. Qt ignores CSS radius on rich-text
spans, so timestamp tags now use cached 2× painted inline pills with rounded ends,
even padding and centered text. Existing companion transcript links wrap the
pill images. Raw answer storage and the evidence contract are unchanged.
BU260 + BU259 + BU252: 23 passed offscreen with sounddevice mocked.
Inspected an actual QLabel render of the owner’s timestamp range.


## 2026-12-13 — BU261: Normalize UI typography to chat
Prepared and executed the owner-requested BU. Moved chat's editorial family stack
into the theme resolver; widget QSS, legacy QFont mapping, display headings and
workspace editorial headings now share it. Resolution is safe before QApplication
and respects pixel paths and explicit monospace. Existing sizes/weights retained.
27 focused tests passed (BU261/260/259/252) with offscreen Qt and mocked audio.
Full suite collection stopped at existing test_summary.py exit(1). Owner should
restart and check Light/Dark and narrow controls. Preserved pre-existing dirty
workspace; no pull, staging, commit or push of unrelated work.

## 2026-12-13 — BU263: Remove redundant workspace labels

Removed idle recording text and its occupied space, including on sidebar toggles.
Removed the conversation heading from the chat layout. Active recording status
and history titles remain. Python compilation passed; visual owner check pending.
Preserved unrelated local edits; no commit or push.

## 2026-12-13 — BU262: Session selector navigation and polished recent sessions

Routed the Chat header selector to the Sessions workspace and added the five
newest suggestions on empty search. Search filters names case-insensitively.
Keyboard and mouse selection use session IDs, including when names and
displayed dates are identical. Suggestion rows use the header font with
theme-aware selection, secondary dates and ellipsis for long names.

Reviewed real Qt Light and Dark captures. The full suite stopped during
collection because the summary fixture requires a local sessions table and
the system-audio fixture requires PulseAudio.
[Captures, focused results and owner checks](design/validation/BU262/README.md).


## 2026-12-13 — BU264: Keep citation styling when reopening chat

Fixed missing persistence of BU260 presentation metadata. Schema 19 adds a
nullable assistant_messages.presentation field through the existing backup and
migration path. Sync/async service dispatch saves the resolved answer mode's
versioned identifier alongside the original answer text. Existing main and
companion loaders restore it. Explicit instruction overrides carry their own
presentation instead of inheriting a different mode's styling. Custom/unknown
modes remain plain; legacy rows are preserved without invented provenance.

Validation: BU264/260/259/246, 28 passed offscreen with sounddevice mocked.
Tests exercise real service saving, repeated UI reload, v18 migration and database
reopen without paid calls or opening the user's database. Full collection exits
in tests/test_summary.py:33 (no transcripts). Owner restart/revisit check pending.
Preserved unrelated dirty checkout edits; no commit or push.

## 2026-12-13 — BU255 closed
- Owner marked BU255 (teal main workspace and shared-control refinement) Done.

## 2026-12-13 — BU200 Read the calendar to prepare sessions (Done, owner check pending)
- `events.py`: calendar list, timed-event reading with attendees, background `EventCache`
  (5-minute refresh, offline JSON cache, cleared on disconnect), current/next matching, folder rules,
  `session_suggestion`. `google_auth.py`: `calendar.readonly` scope, granted scopes recorded,
  `can_read_events()` (older sign-ins reconnect once).
- New Session pop-up pre-fills name/folder from the current event, shows attendees and an
  "Up next … Start" row; it reads only the cache. Settings → Calendar gains "Prepare sessions from
  your calendar" (read, auto-fill, calendar choice, folder rules, reconnect hint).
- Tests: `tests/test_bu200.py` 18 passed; `tests/test_bu130.py` scope list updated. Full suite
  (offscreen, `tests/test_summary.py` ignored because it calls `exit(1)`): 1806 passed, 76 failed,
  12 skipped. The same 75 fail without BU200; `test_bu128` only fails in the full-run order.
- Outside Allowed Files: `google_auth.py`, `tests/test_bu130.py` (re-consent task). Attendees are not
  stored on sessions yet.
- BU200 fix: `google_auth.load_client` now loads the project `.env` itself; the app only read it during the OpenRouter key lookup, so "Load my calendars" failed with "client no longer available" when that key came from the keyring.
- BU200 polish: calendar choices are outlined, tickable rows below "Load my calendars" (accent box when chosen); the Settings page grows to fit them.

## 2026-12-13 — BU247 Connected agenda and five-minute reminder (Done, owner check pending; Outlook not done)
- `calendar_sync/agenda.py`: provider interface (`GoogleAgendaProvider` over BU200's shared cache), local-day
  grouping (earlier events, overnight events, time zones), "Canceled:" filtering, `ReminderTracker`
  (once per occurrence; a moved event reminds again).
- `events.py`: shared cache now fetches local midnight → +8 days (`list_agenda_events`, up to 250/calendar);
  `parse_event` drops "Canceled:"/"Cancelled:" titles.
- `workspace/agenda.py`: agenda under the Chat composer with "+ Next 7 days", rows reuse BU246's actions
  (Open overview / Prepare / Start / "Already recording"); dismissible reminder banner above the workspace.
  Refresh every 30 s from cache only; network fetch stays in the cache's background thread.
- Outlook left out: no Microsoft desktop OAuth registration (owner confirmed). Recorded as remaining in BU247.md.
- Tests: `tests/test_bu247.py` 10 passed; BU246/BU200 still pass. Full suite vs. baseline: no new failures
  from BU247; 17 `test_bu145`/`test_bu149` prompt-golden failures come from the uncommitted local
  `preferences.json` (they fail on the baseline too with that file).

## 2026-12-14 — BU201 Pre-meeting briefs (Done, owner check pending)
- `src/assistant/brief.py` (Qt-free, offline): related past sessions by attendees (in the "Attendees: …"
  description of calendar-prepared sessions; emails also match "ana.lopez" → "Ana Lopez"), the event's folder
  rule and title similarity (numbers and words like "meeting"/"class" ignored). Skips prepared-only sessions and
  sessions at/after the event. Adds open action items and "Open Questions"/"unclear points" bullets from
  summaries. No related session → no brief. Cached 5 min per event occurrence.
- New Session pop-up: "Last time — <event>" block with "Open last session" (current event, else up next).
- BU247 reminder banner shows the brief and "Open last session"; while briefs are on, its lead time is the
  brief setting (default 5 min), so there is still one reminder system.
- Settings → Calendar → "Pre-meeting briefs": on/off, minutes before (1–60), past sessions (1–10).
- No schema change. Outside Allowed Files: `settings_dialog.py`, `workspace/agenda.py`, `workspace/__init__.py`.
- Tests: `tests/test_bu201.py` 13 passed; BU200/BU247 still pass. Full suite (offscreen, `test_summary.py`
  ignored): 1829 passed, 76 failed, 12 skipped, which matches the baseline; e.g. `test_bu224` fails 8/12 with and without BU201.

## 2026-12-14 — BU265 Agenda event cards under the Chat composer (Done, owner check pending)
- `calendar_sync/agenda.py`: `AgendaItem.all_day` (whole local days, as the Outlook→Google sync writes all-day
  events as 00:00–00:00) and `next_items(agenda, n)` (running timed event first, past items left out).
- `workspace/agenda.py`: `AgendaEvent` frame (card or row) borrowing BU246's prepare/open/start logic; click,
  Enter or Space prepares or opens; hover, focus ring and pointer cursor from theme tokens. `AgendaPanel` now has
  the "UP NEXT" caption, up to 4 equal cards (4/3/2 by width), a round ▾/▴ arrow ("Show all upcoming events")
  and the 7-day list without empty days, centred at the composer's max width. Removed the Prepare/Open buttons
  and the "+ Next 7 days" toggle. Wiring in `workspace/__init__.py` unchanged (`days()` now always 7).
- Checked renders offscreen in light and dark at 900/640/520/400 px.
- Tests: `tests/test_bu265.py` 5 passed; `test_bu247.py` updated; BU201/BU246 still pass. Full suite
  (offscreen, `test_summary.py` ignored): 1834 passed, 76 failed, 12 skipped, which matches the baseline.

### 2026-12-14 — BU265 owner refinement: agenda typography
- Gave expanded agenda titles and day headings explicit 14px sizing, time labels 12px sizing, and reset inherited letter spacing for an even reading rhythm.
- Prepared state marks now use the theme's green success colour, on cards and list rows.
- Owner check: reopen the expanded agenda and confirm the text sizes and green Prepared marks in light/dark themes.
- Validation: Python syntax compilation and `git diff --check` pass. Focused pytest runs stall without output in this environment; no passing test result claimed. Git sync is blocked by pre-existing local environment/preferences changes, left untouched.


BU243 owner correction (2026-12-14): window arrangement is shared across conversations.
Single/split panes and divider sizes follow the latest choice rather than a saved
conversation layout. Escape still clears scope and opens Chat home; reopening a
session chat restores the shared arrangement, including an explicitly single Chat
pane. Draft and reading position remain per conversation. Owner check pending.

Validation for this correction: compileall and git diff --check passed. Focused
and full pytest runs stalled without output and were interrupted; a focused
retry with plugin autoload disabled was bounded by a 45-second timeout. Tests
are not reported as passing. Existing dirty checkout preserved; no commit/push.


BU265 startup correction (2026-12-14): cached calendar cards were rendered during
central-widget construction, before SessionManager existed, raising
`AttributeError: 'NoneType' object has no attribute 'db'` in AgendaCard. Agenda
refresh now waits for the manager, with an explicit refresh immediately after
manager initialization. Added regression coverage for pre/post-manager refresh.
Compilation, isolated startup-guard execution and diff whitespace checks pass.
Desktop launch check pending; existing local work preserved.

Focused pytest retry timed out after 35 seconds without output; no passing
pytest result claimed.


BU202 — Detect meetings automatically (2026-12-14, Lane B): new
`src/app/meeting_detector.py` (Windows mic-in-use backend, app matching,
`MeetingDetector` state machine, `MeetingPrompt`, `MeetingWatcher` polling every
3 s). `window.py`: `_init_meeting_detector` and `_meeting_*` callbacks (name from
the running calendar event, else "<App> call"; stop only while recording).
`settings_dialog.py`: Calendar → Meeting detection card. `tests/test_bu202.py`:
16 tests pass (matching, fake registry, state machine, watcher never records
without a click, auto start/stop, never-for-this-app, window and settings).
Full suite (excluding the script-style `tests/test_summary.py`, which exits on
import): 76 failed / 1855 passed; the same 76 fail with BU202 wiring disabled,
so none are new. Owner check pending on Windows (Zoom, Teams, Meet in a browser).
Also added the BU266 spec (auto-folder meetings and the "Last meetings" summary).

BU202 Linux backend (2026-12-14, owner request): `linux_mic_users` reads `pactl list
source-outputs` (PulseAudio/PipeWire), skips corked streams, 1 s timeout, empty set when
pactl is missing. Verified live: a Zoom call in Microsoft Edge shows as `msedge` → browser
call. 18 BU202 tests pass. macOS stays in BU203.

BU269 — One preferences module with safe, atomic writes (2026-12-19, Lane A): new
`src/preferences.py` with a process-wide lock, merge-on-write, atomic write with
fsync, and refuse-on-unreadable (keeps a `.bad-<timestamp>` copy, raises
`PreferencesError`). Moved the readers/writers in window, setup wizard (drops
`QSaveFile`), Google auth, session manager (`_store_preference` no longer writes
`{}` + one key over a bad file), action items, voiceprints, engines, screenshot
capture, MCP server and `main.py`. Note: `window._update_preferences` now treats a
`None` value as "remove the key". `tests/test_bu269.py`: 6 tests; BU119 tests pass
unchanged. Full suite (offscreen, `test_summary.py` ignored): 77 failed, the same
77 as the pre-change baseline, so none are new.

BU270 — Shared AI completion and JSON-reply parsing (2026-12-19, Lane B): new
`src/ai/llm.py` with `complete(messages, error_cls=)` (wraps `SummaryError` in the
same "Could not reach the AI service. Check Settings → AI. (…)" message),
`parse_json_list(reply, error_cls=, retry_hint=)` and `clock`. `SummaryGenerator`
gained a public `complete`; `_call_api` is now only used inside
`summarization/generator.py`. The three `default_call`s, two `_parse_json`s and the
two `HH:MM:SS` `_clock`s now delegate (each module keeps its `call=` injection
point and error class). Enhance's `_parse_json` now also returns [] for a non-list
JSON value instead of iterating it. Not merged: `build_messages`/`parse_reply` in
enhance vs study (different prompts, inputs and outputs — note blocks with image
context vs. citation-linked study items), and `agenda._clock` (formats a datetime
as `HH:MM` in a time zone, not a timestamp as `HH:MM:SS`). `tests/test_bu270.py`:
11 tests. Full suite (offscreen, `test_summary.py` ignored): 77 failed, same set as
the baseline except a one-off flaky `test_bu248` that passes on rerun.

## 2026-12-19 — BU271: Repo hygiene, dead code and silent errors
Removed the uncalled `Database.recreate_database()`. Bare `except:` in
`assistant/service.py` and `app/window.py` (the date-format fallback) became `except Exception:`.
Silent `pass` blocks in `assistant/service.py` (6), `screenshot_viewer.py` (1) and `window.py`
(RAG cache invalidation, session-manager close) now log at debug with `exc_info`; the ones in
`session_resolver.py` and the window shutdown already carried a reason comment and were left.
Control flow unchanged. `.venv/` untracked (local folders untouched; `.venv/` and `.venv*/`
ignored). `src/app/workspace/validation/` moved to `docs/validation/`; tests BU243–245 now
write renders there. No packaging spec lists `src/` data. `tests/test_bu271.py`: 3 tests.
Full suite (offscreen, `test_summary.py` ignored): 59 failed vs the 77 baseline, none new.

## 2026-12-19 — BU272: Split window.py, part 1
Moved code verbatim from `src/app/window.py` (10,229 → ~5,970 lines) into the new
`src/app/main_window/` package: `threads.py` (AssistantQueryThread, RagBackfillThread),
`records.py` (TranscriptRecord), `speaker_settings.py`, `recording.py` (_CloudLiveEngine,
_RecordingTranscriptionWorkers, _RecordingSessionManager), `sidebar.py` (folder helpers,
SessionDragFilter, FolderSidebar, SessionSuggestionDelegate), and MainWindow mixins
`preferences_mixin`, `transcript_mixin`, `search_mixin`, `summary_mixin`, `notes_mixin`,
`folders_mixin`, `mute_mixin`. `window.py` re-imports every moved name. Mixins import helpers
still defined in `window.py`, so their imports sit just before `class MainWindow`.
Deviations: the pane/find controllers stay in `window.py` (BU098/BU099 parse its source);
`_upload_transcript_from_all_sessions` stays (BU137 patches `window.QMessageBox`);
names that tests patch on `src.app.window` (`QMessageBox`, `QMenu`, `QDialog`, `choose_folders`,
`on_battery`, `set_selected_model`) are reached through `main_window.WindowName`, a proxy that
looks them up on `window` at each use. Moved modules copy the
window import block (unused imports to prune in BU273). `tests/test_bu272.py` added.


## 2026-12-19 — BU273: Split window.py, part 2, and settings_dialog.py into cards
Moved code verbatim (AST-driven, line ranges) with no behaviour change.
`src/app/window.py` ~5,970 → ~1,180 lines. New `MainWindow` mixins in `src/app/main_window/`:
`workspace_mixin` (central widget, sidebars, status bar), `assistant_mixin` (chat, scope offers,
reindex, candidates, past conversations), `detached_assistant_mixin`, `all_sessions_mixin`,
`import_export_mixin` (export, uploads, diarization), `sessions_mixin` (session list, scope,
completer), `capture_mixin` (start/stop/pause, live status, meeting detector), `menus_mixin`
(logs, startup window, quit/restart). Kept in `window.py`: `__init__`, Qt event overrides (they use
`super()`), `_init_session_manager`, pane focus/find (BU098/BU099 parse them), the search QSS
constants, `_upload_transcript_from_all_sessions` (BU137), `closeEvent`. Patched names reach moved
code through BU272's `WindowName` proxy (now also `AssistantQueryThread`).
`src/app/settings_dialog.py` 3,718 → ~330 lines (shell, nav, save). `src/app/settings/`: `common`
(PixelToggle, _SettingCard, styles), `ai_service`, `power` (`on_battery`), `transcription`,
`appearance`, `draft`, `answer_modes`, and page mixins `storage`, `ai_page`, `calendar`,
`general`, `audio`, `integrations`, `privacy`, `about`. `settings_dialog` re-exports every moved
name; `settings.SettingsName` proxies `on_battery` so tests patching `settings_dialog.on_battery`
still apply. `_AnswerModesCard` imports `SettingsDialog` lazily to avoid a cycle. New modules only
import the names they use; BU272 modules' unused imports were left as they were.
`tests/test_bu273.py`: 26 tests. Full suite (offscreen, `test_summary.py` ignored): 59 failed,
the same set as the baseline.

## 2026-12-20 — BU274: One styling system
Inventory: 1,289 hex literals in 33 `src/app` modules outside `theme.py` (142 distinct colours
ignoring case; `ui_kit/editorial.py` had none). Token map: each distinct colour became a named
`theme.PALETTE` token (hue family + lightness, e.g. `AMBER_200 = "#F6E0A6"`, letter suffix on
clashes; `_LEGACY_ROLES` semantic role noted as a comment). The full map is the `PALETTE` class
itself. Literals were rewritten mechanically with a tokenize-based script: whole-string literals
→ `_C.NAME`; literals inside strings → f-strings with `{`/`}` escaped (same runtime text, so
`.format`/`%` users are unaffected); comments/docstrings name the token. Values are the same
classic colours, so `REMAP` still produces light/dark; only three lowercase literals
(`#0066cc`, `#0078d4`, `#c9a227`) became uppercase. `pixel_theme.py` is now a thin QSS adapter over
`theme` tokens. `tests/test_bu274.py` (4 tests) scans string/comment tokens for new literals.
Outside Allowed Files (needed to keep tests green): `test_bu100.py`/`test_bu129.py` exec
extracted `pixel_widgets` functions and now pass `_C` into that namespace; `test_bu223.py`'s
companion-palette check also resolves `_C.NAME` tokens. No screenshots taken (headless session);
before/after light/dark comparison is the owner check. Full suite (offscreen, `test_summary.py`
ignored): 59 failed, the same set as the baseline.

## 2026-12-20 — BU275: Docs diet and code map

`docs/current_state.md` (160 KB) moved verbatim to `docs/archive_current_state.md`; the live file is
rewritten as ~4 KB working memory (in flight, recent structure changes, gotchas, test baseline).
Devlog entries before 2026-12-12 (BU240) moved verbatim to `docs/archive_devlog.md` (devlog 214 KB →
~50 KB); checked with `diff` that archive + new = old. New `docs/code_map.md` (feature → modules →
main class/function → tests, 28 rows, read from `src/`). AGENTS.md: code map in "Where things are",
"After a BU" rule to update it and keep current_state short, new "Working outside a BU".
`tests/test_bu275.py` checks every backticked path in the code map exists and the size limits.
Full suite (offscreen, `test_summary.py` ignored, as BU274): 59 failed, same set as the baseline.

## 2026-12-21 — BU276: repeatable BU verification

- Added the project-local `verify-bu` skill and Claude Code link. A fresh clone resolves both
  paths to the same file. Codex lists the skill. Full invocation remains unverified due to network
  access in Codex and login in Claude Code.
- Replaced the import-time summary script with an isolated persistence test. Collection succeeds
  with database and network connects blocked. Summary, BU265 and BU269 focused tests passed
  (12 passed); the BU265 startup and responsive-card tests in local commit `3e2142f` passed
  separately (2 passed, 4 deselected). BU265 owner checks remain pending.
- Full offscreen pytest timed out. A diagnostic collected 2,007 tests with one SoundCard
  import error in `tests/test_system_audio.py`. The retry without that file also timed out at
  collection. See BU276 for commands and remaining verification steps.

## 2026-12-21 — BU277 reproducible desktop test-suite baseline

- Claimed Lane A in a separate clone at `422a484` and reused the documented
  Python 3.12 environment.
- Moved SoundCard initialization and microphone recording behind manual script
  entry points. Used null ALSA for the headless PortAudio probe and ran
  application-wide Qt stylesheet checks in fresh Qt processes.
- Verified revision `b27c501` with two full offscreen runs from fresh test
  state (140.24 s and 134.83 s). Both collected 2,005 tests,
  with 1,926 passed, 65 failed, 14 skipped and 0 errors. The exact failure and
  skip IDs matched. Six failures require sockets denied by the reference runner.
- Recorded the environment, reproduction commands, exact outcomes and reasons
  in BU277 and setup. Marked BU277 Done. BU266 and the BU274 visual owner check
  are available for separate follow-up.

## 2026-12-29 — BU278: Apple-inspired visual polish (Lane A)

- Synced first: rebased the owner's unpushed Dec 21 refinements (Search dialog, Delete-conversation
  dialog, mute toggles in the tab strip, composer shadow, resume from All Sessions, plain message
  boxes) onto the BU272/273 split modules; BU243's layout test now follows the shared-arrangement
  owner correction. The local Apple spec was renumbered BU277 → BU278 (origin already had BU277).
- Kickoff (owner): keep teal accent, replace the clean look (no toggle), companion first.
- Tokens: `theme.SPACE`/`RADIUS`/`FONT_SIZE`/`SHADOW`/`MOTION_MS` (+ `px()`, `strong_weight()`), Apple
  neutrals in both token files, system sans font. `ui_kit/polish.py` helpers.
- Surfaces: 264 off-scale layout values in 30 files moved to the SPACE scale (pixel themes keep theirs
  through `theme.px`); 12/14 px radii; token shadows; meeting-card slide-in and popover fade/slide,
  both off under Reduce motion; teal pill primaries; Apple-style Settings switch.
- Tests: `tests/test_bu278.py` (spacing guard, contrast ≥ 4.5:1 for all text pairs in Light and Dark,
  reduced motion, helpers, offscreen renders). Updated weight/family expectations in
  `tests/test_bu153.py` and `tests/test_bu261.py`.
- Full offscreen suite (BU277 environment): BU278 62 failed / 1953 passed / 15 skipped vs. 61 / 1941 / 14
  on the pre-BU278 commit `e2ef1f9`; the one extra (`test_bu153::test_native_marker...`, weight 600 vs
  500 on fonts without semibold) is fixed, so the failure set equals the baseline.
- Before/after renders (light/dark) in `docs/validation/bu278-renders/` (gitignored PNGs). Owner check pending.

## 2026-12-30 — Calendar reminder as a desktop notification (outside a BU)
- Owner request: pop-ups should be system pop-ups. The event reminder now uses an OS notification
  (`ReminderBanner._notify_desktop` → `MainWindow._show_desktop_notification`, tray `messageClicked`
  runs Prepare); the in-window banner stays as the fallback and for folder-move Undo. New setting
  `calendar_reminder_notifications` (default on) in Settings → Calendar. Transcript-ready uses the same
  helper. Tests: `tests/test_desktop_notifications.py`. Full offscreen suite: 61 failed, same IDs as HEAD.

## 2026-12-30 — BU266: Settings checkbox for folder suggestion (Lane B, BU still In Progress)

- The reminder's folder suggestion could only be turned off through the `suggest_calendar_folder` pref.
  Settings → Calendar → "Prepare sessions from your calendar" now ends with **Suggest a folder in the
  event reminder** (default on, tooltip explains the clues and Undo). Shared constant
  `PREF_SUGGEST_FOLDER` in `src/calendar_sync/agenda.py` (stored key unchanged), used by the banner and
  the card. Tests in `tests/test_bu266.py`; the two known `test_bu201` `last_button` failures remain.
