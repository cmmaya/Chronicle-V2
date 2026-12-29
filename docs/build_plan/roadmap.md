# Roadmap Execution Order (BU171–BU251)

This file decides **what to build next and who builds it**. BU numbers are identifiers, not the order.
Two AIs can work at once: one on **Lane A**, one on **Lane B**. Inside a lane, go top to bottom.
A BU may start when its `Dependencies: Required` are Done and it is not claimed (see `AGENTS.md`, "Working with two AIs").
**Solo** BUs are done by one AI while the other lane waits or finishes its previous phase.

| Label | Meaning |
|---|---|
| 🟢 Autonomous | An AI can build and validate it alone. |
| 🟡 Owner check | An AI builds and tests it (mocks/fixtures); you do a short real-world check, collected in Phase 4 (or at the end of its phase for 6–7). The BU can be marked Done (pending owner check) so later BUs are not blocked. |
| 🔴 Needs owner setup | Do not start until you provide what is listed (accounts, keys, hardware, decisions). Kept at the end. |

## UI/UX — Desktop redesign

Use this order for redesign work. BU239 and BU240 produce previews only. An owner selection closes each gate. These units replace the execution path of the older BU229/BU230 design proposals; skip those two entries below. BU247 can wait for account setup while independent work proceeds.

- [BU239](BU239.md) — Choose the Chat home theme
- [BU240](BU240.md) — Choose the session overview layout
- [BU241](BU241.md) — Shared desktop design system
- [BU242](BU242.md) — Chat home and workspace navigation
- [BU243](BU243.md) — Dock Chat, Notes and Transcript
- [BU244](BU244.md) — Sessions explorer and search
- [BU245](BU245.md) — Session overview and focused views
- [BU246](BU246.md) — Prepare calendar sessions and reuse on record
- [BU247](BU247.md) — Connected agenda and five-minute reminder
- [BU265](BU265.md) — Agenda event cards under the Chat composer (Lane B, 🟡): up to 4 click-to-prepare cards, arrow opens the fixed full list — Done (owner check pending)
- [BU248](BU248.md) — Simplify Settings and modal editing
- [BU249](BU249.md) — Recording responsiveness and motion audit

## Later desktop — after the redesign

- [BU250](BU250.md) — Local session audio playback (Lane A, 🟡). Pending; requires
  BU173, BU245 and BU249. Explicitly deferred: current UI/UX work must not include
  playback controls. Transcript timestamps can still navigate transcript text.

- [BU266](BU266.md) — Auto-folder meetings and the "Last meetings" summary (Lane B, 🟡).
  Pending. Folder suggestion by name/time/source, reminder with "See last meetings summary",
  2–3 latest folder meetings with links, several templates per session.

- [BU267](BU267.md) — Folders become Projects: shared documents, calendar assignment and a living
  overview (Lane B, 🟡). Pending — **initial idea; re-planned with the owner when picked up**. Rename to
  Project, project documents shared by its sessions, assign calendar events with a suggested project,
  project overview, cumulative project summary updated from each new session summary.

- [BU268](BU268.md) — Faster, steerable auto-answer with concise answers (Lane B, 🟡). Pending;
  **measure first, then kickoff agreement with the owner before coding**. Live focus switch
  (any question / aimed at me), lower latency, one-line + bullets format, cleaner answer cards.

- [BU251](BU251.md) — Add documents to the companion's session (Lane B, 🟡).
  Pending; requires BU148, BU241 and BU248. Future attachments through the existing companion +;
  static mockups do not implement upload/attachment behaviour.

## Tech-debt refactors (audit 2026-12-19, see `docs/tech_debt_audit.md`)

BU277 is complete. BU266 can resume and the BU274 visual owner check is ready.

- [BU269](BU269.md) — One preferences module with safe, atomic writes (Lane A, 🟢). Done.
- [BU271](BU271.md) — Repo hygiene, dead code and silent errors (Lane A, 🟢). Done.
- [BU272](BU272.md) — Split window.py, part 1 (Lane A, 🟢, **Solo on `window.py`**). Requires BU269. **Done.**
- [BU270](BU270.md) — Shared AI completion and JSON-reply parsing (Lane B, 🟢). Done.
- [BU273](BU273.md) — Split window.py part 2 + Settings cards (Lane B, 🟢, **Solo on both files**). Requires BU272.
- [BU274](BU274.md) — One styling system (Lane B, 🟡). Requires BU273. **Done (owner check pending).**
- [BU275](BU275.md) — Docs diet and code map (either lane, 🟢). Best after BU273. **Done (2026-12-20).** Its code map and working-memory docs carry forward into BU277.
- [BU276](BU276.md) — Repeatable verification for Builder Units (Lane B, 🟢). **Done (2026-12-21).**
- [BU277](BU277.md) — Reproducible desktop test-suite baseline (Lane A, 🟢). **Done (2026-12-21).** Requires BU275 and BU276.
- [BU278](BU278.md) — Apple-inspired visual polish (🟡 desktop check). Requires BU274. Keeps teal; replaces the clean look. **Done (owner check pending) (2026-12-29).**

## Phase P — PRIORITY: Companion window and new UI (owner decision, 2026-12-07)

**Do this phase before anything else that is startable.** The app becomes companion-first: one small
auxiliary window for live sessions (Notes · Transcript · Chat, Start/Stop top left, Home opens the main
window), the main window stays in the background unless invoked. Philosophy: the companion stays simple;
customisation and granular data live in the main window and Settings.

Order: **BU223 alone first** (it creates `src/app/companion/` with one module per view). Then up to four
agents in parallel, each in its own files: BU224 (flow), BU225 (transcript), BU226 (notes), BU227 (chat).
BU225 and BU227 share one interface (`chat_view.post_auto_answer/explain`, defined in BU227's spec): BU227's
agent owns `chat_view.py`; BU225 codes against the interface and its tests use a fake chat view.
BU228 after BU227. Look (owner): the reference screenshot gives sizes and distribution only; the companion
keeps Chronicle's dark-blue retro fonts and icons. BU229/BU230 (corporate restyle) are deferred 🔴 until
the owner asks for them and gives reference images.

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU223 | Companion Window Shell | Solo | 🟡 | Open it beside a real call; size, placement, matches the reference |
| 2 | BU224 | Companion-First Flow | A | 🟡 | Launch, start, stop: only the companion shows until Home |
| 3 | BU226 | Companion Notes View With Enhance | A | 🟡 | Notes during a real call, then Enhance; no typing lag |
| 4 | BU225 | Companion Transcript View: Explain And Auto-Answer | B | 🟡 | Explain a selection; a spoken question gets answered in Chat |
| 5 | BU227 | Companion Chat View | B | 🟡 | Ask about the live meeting; switch answer mode |
| 6 | BU228 | Custom Answer Modes | B | 🟡 | Create a mode and use it in the companion |
| 6b | BU236 | One-Click Enhance: Polish Notes Without Changing Them | B | 🟡 | Rough notes + an in-note instruction + a screenshot → Enhance; same meaning and tone; Undo restores |
| 6c | BU237 | Remove The Old Transcripts Window | B | 🟡 | A companion session with Auto answers; Notes from a small main window never opens "Transcriptions" |
| 7 | BU229 | Corporate Design System And Companion Restyle | Solo | 🔴 | **Reference images** + approve the design skill/system |
| 8 | BU230 | Corporate Restyle Of Main Window, Settings And Dialogs | Solo | 🔴 | Review screenshots of each restyled screen |

## Phase S — Summary templates (owner decision, 2026-12-08)

**Next after Phase P's startable BUs** (Phase P's remaining BU229/BU230 are 🔴 and wait for the owner).
Templates become lists of sections (title + one short instruction, with word limits); Chronicle's own
sections (Overview, Key Points, Due Dates with calendar cards, Decisions, Open Questions) are reusable in
any template. Settings gets a Summary page; the summary window switches template and regenerates; auto
summaries can use screenshot context.

Order: **BU231 alone first** (data model + one schema bump). Then BU232 and BU234 can run in parallel
(BU232 owns `templates_dialog.py`, BU234 owns the summary-window methods in `window.py`). BU233 after
BU232; BU235 last.

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU231 | Templates Made Of Sections | B | 🟢 | — |
| 2 | BU232 | Template Editor With Section Rows | B | 🟡 | Create a template with + and a reused Due Dates section; try the limits |
| 3 | BU234 | Switch Template And Regenerate In The Summary | A | 🟡 | Regenerate with another template, then Previous version |
| 4 | BU233 | Settings → Summary Page | B | 🟡 | Change the default template and a folder default |
| 5 | BU235 | Describe Screenshots Before The Summary | B | 🟡 | A slide never read aloud appears in the summary |
| 6 | BU238 | Each Section Chooses Its Context | B | 🟡 | A section with Notes/Screenshots ticked uses them; switch visible at the top of Settings → Summary |

## Phase 1 — Foundations (autonomous)

Storage settings and audio savings (Lane A) in parallel with the AI provider layer and MCP (Lane B).

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU171 | Storage & Performance Settings Page | A | 🟢 | — |
| 2 | BU172 | Compress Session Audio After Recording | A | 🟢 | — |
| 3 | BU173 | Use Compressed Audio Everywhere | A | 🟢 | — |
| 4 | BU174 | Audio Retention Setting | A | 🟢 | — |
| 5 | BU175 | Storage Breakdown And Clean-Up Actions | A | 🟡 | Visual check of the Storage page on Windows |
| 6 | BU176 | Lighter Screenshots | A | 🟢 | — |
| 7 | BU185 | AI Provider Layer | B | 🟡 | Optional: confirm a local Ollama/LM Studio model answers offline |
| 8 | BU186 | AI Provider Settings | B | 🟡 | Upgrade your real Windows install and confirm your OpenRouter key and model were kept |
| 9 | BU187 | MCP Server: Let Coding Agents Read Your Sessions | B | 🟢 | — |
| 10 | BU188 | Connect To Claude Code / Codex Settings Page | B | 🟡 | Paste the generated setup into Claude Code and Codex and ask about a session |

## Phase 2 — Engines and organisation (autonomous)

Transcription engines and processing modes (Lane A) in parallel with folders, templates, notepad and export (Lane B).

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU177 | Transcription Engine Interface | A | 🟢 | — |
| 2 | BU178 | Cloud Transcription Engines | A | 🟡 | Provide Groq / OpenAI / Deepgram test keys to validate the real services (built and tested with mocks first) |
| 3 | BU179 | Transcription Settings And Privacy Notice | A | 🟡 | Windows UI check; test a cloud engine with your key |
| 4 | BU180 | Processing Modes: Live, Light, Or After The Meeting | A | 🟡 | Record a Light-mode session on a mid-range laptop and confirm low CPU |
| 5 | BU181 | Hardware Check And Recommended Setup | A | 🟡 | Run the setup wizard on a weak and a strong machine |
| 6 | BU182 | Low-Resource Tuning | A | 🟡 | Measure RAM/CPU during a real call on Windows; int8 check needs an AVX-VNNI CPU |
| 7 | BU184 | Resource Benchmark | A | 🟢 | — |
| 8 | BU189 | Folders And Tags (Data Model) | B | 🟢 | — |
| 9 | BU190 | Folders In The Interface And Folder-Wide Questions | B | 🟡 | Visual check of the folder sidebar and drag-and-drop |
| 10 | BU193 | Custom Templates | B | 🟡 | Visual check of the template editor |
| 11 | BU191 | Live Notepad | B | 🟡 | Take notes during a real call; check for typing lag and the focus hotkey |
| 12 | BU192 | Enhance My Notes | B | 🟡 | Judge the quality of enhanced notes on two real sessions |
| 13 | BU194 | Export Sessions | B | 🟡 | Open exported files in Word, a PDF viewer and Obsidian |

## Phase 3 — Knowledge features (autonomous)

Speakers and languages (Lane A) in parallel with action items and study mode (Lane B).

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU196 | Name The Speakers | A | 🟢 | — |
| 2 | BU197 | Remember Voices Across Sessions | A | 🟡 | Confirm a known voice is recognised in a new real session |
| 3 | BU205 | Languages And Mixed-Language Sessions | A | 🟡 | Record a mixed Spanish/English session; review the Spanish interface wording |
| 4 | BU198 | Action Items | B | 🟡 | Judge action-item quality on real sessions |
| 5 | BU199 | Study Mode | B | 🟡 | Judge study-mode output on a real course folder |

## Phase 4 — Owner checks

You validate everything marked 🟡 in phases 1–3 (list below). The AIs fix what you report.

| BU | What you check |
|---|---|
| BU175 Storage Breakdown And Clean-Up Actions | Visual check of the Storage page on Windows |
| BU185 AI Provider Layer | Optional: confirm a local Ollama/LM Studio model answers offline |
| BU186 AI Provider Settings | Upgrade your real Windows install and confirm your OpenRouter key and model were kept |
| BU188 Connect To Claude Code / Codex Settings Page | Paste the generated setup into Claude Code and Codex and ask about a session |
| BU178 Cloud Transcription Engines | Provide Groq / OpenAI / Deepgram test keys to validate the real services (built and tested with mocks first) |
| BU179 Transcription Settings And Privacy Notice | Windows UI check; test a cloud engine with your key |
| BU180 Processing Modes: Live, Light, Or After The Meeting | Record a Light-mode session on a mid-range laptop and confirm low CPU |
| BU181 Hardware Check And Recommended Setup | Run the setup wizard on a weak and a strong machine |
| BU182 Low-Resource Tuning | Measure RAM/CPU during a real call on Windows; int8 check needs an AVX-VNNI CPU |
| BU190 Folders In The Interface And Folder-Wide Questions | Visual check of the folder sidebar and drag-and-drop |
| BU193 Custom Templates | Visual check of the template editor |
| BU191 Live Notepad | Take notes during a real call; check for typing lag and the focus hotkey |
| BU192 Enhance My Notes | Judge the quality of enhanced notes on two real sessions |
| BU194 Export Sessions | Open exported files in Word, a PDF viewer and Obsidian |
| BU197 Remember Voices Across Sessions | Confirm a known voice is recognised in a new real session |
| BU205 Languages And Mixed-Language Sessions | Record a mixed Spanish/English session; review the Spanish interface wording |
| BU198 Action Items | Judge action-item quality on real sessions |
| BU199 Study Mode | Judge study-mode output on a real course folder |

Also: finish BU170 (diarization QA) and the Windows-only manual checks noted in older BUs (this development machine runs Linux, so Windows UI/audio/hotkey behaviour needs you).

## Phase 5 — Desktop integrations needing your setup

Notion, Google Calendar read, meeting detection (Lane B); macOS/Linux and GPU (Lane A).

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU195 | Send To Notion | B | 🔴 | Create a Notion integration, share a test page with it, give the token |
| 2 | BU200 | Read The Calendar To Prepare Sessions | B | 🔴 | Add the Calendar read-only scope to the Google Cloud OAuth consent screen |
| 3 | BU201 | Pre-Meeting Briefs | B | 🔴 | Real calendar events with attendees to test briefs |
| 4 | BU202 | Detect Meetings Automatically | B | 🔴 | A Windows machine to test meeting detection with Zoom/Teams/Meet |
| 5 | BU203 | macOS And Linux Audio Capture | A | 🔴 | A Mac (macOS 13+) for ScreenCaptureKit; Linux part can be built on this machine |
| 6 | BU204 | macOS And Linux Hotkeys, Keychain And Installers | A | 🔴 | Mac for hotkey/keychain/.dmg (Apple Developer ID for signing); Linux AppImage testable here |
| 7 | BU183 | GPU Acceleration | A | 🔴 | A machine with an NVIDIA (CUDA) or DirectML-capable GPU |

## Phase 6 — Chronicle Cloud (ARCHIVED — Next Phase)

> **Archived — Next Phase (owner decision, 2026-12-07).** Cloud and mobile are on hold; work concentrates on the current desktop app. Do not start these BUs. Their files are in `docs/build_plan/next_phase/` (see its README). The tables below are kept for reference.

BU206 → BU207 → BU208 run solo (one AI). Then Lane A: usage, AI proxy, cloud transcription; Lane B: sync, data controls, sharing.

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU206 | Cloud Backend Foundation | Solo | 🔴 | Choose and create the hosting account (Fly.io/Railway/Render), PostgreSQL, a domain; confirm the stack |
| 2 | BU207 | Accounts And Sign-In | Solo | 🔴 | Create Google and GitHub OAuth apps; an email sending service for magic links |
| 3 | BU208 | Subscriptions And Billing | Solo | 🔴 | Create the payment provider account (Paddle/Lemon Squeezy/Stripe), products and prices; decide plan limits |
| 4 | BU209 | Plan And Usage In Settings | A | 🟡 | Review usage limits and wording |
| 5 | BU210 | Chronicle AI Proxy | A | 🔴 | Company API keys for the AI providers with zero-data-retention where offered; approve the model catalogue |
| 6 | BU211 | "Chronicle AI" Provider In The App | A | 🟡 | Try Chronicle AI with a test subscription |
| 7 | BU212 | Chronicle Cloud Transcription | A | 🔴 | Company Groq/Deepgram account for hosted transcription |
| 8 | BU213 | Sync Data Model (Desktop) | B | 🟢 | — (Done; stays active, no visible change) |
| 9 | BU214 | Cloud Storage And Sync | B | 🔴 | Create the object storage bucket (e.g. Cloudflare R2) and keys; test sync between two computers |
| 10 | BU215 | Data Controls: Export, Delete, Region | B | 🔴 | Privacy policy text reviewed by you (legal review recommended) |
| 11 | BU216 | Share Links | B | 🟡 | Test sharing from your account |
| 12 | BU217 | Web Viewer For Shared Sessions | B | 🟡 | Open shared pages on a phone and a desktop browser |
| 13 | BU218 | Shared Folders | B | 🟡 | Invite a second account to a shared folder |

## Phase 7 — Mobile (ARCHIVED — Next Phase)

> **Archived — Next Phase (owner decision, 2026-12-07).** Cloud and mobile are on hold; work concentrates on the current desktop app. Do not start these BUs. Their files are in `docs/build_plan/next_phase/` (see its README). The tables below are kept for reference.

BU219 solo, then Lane A: recording; Lane B: assistant/study, reminders.

| Order | BU | Name | Lane | Owner | What you provide / check |
|---|---|---|---|---|---|
| 1 | BU219 | Mobile App Foundation | Solo | 🔴 | Expo account; Apple Developer and Google Play accounts; an iPhone and an Android phone for testing |
| 2 | BU220 | Mobile Recording And Upload | A | 🔴 | Record 90 minutes on both phones with the screen off |
| 3 | BU221 | Mobile Assistant, Notes And Study | B | 🟡 | Try the assistant and study screens on a phone |
| 4 | BU222 | Mobile Reminders And Briefs | B | 🔴 | Push notification credentials (APNs / FCM via Expo) |

## Shared files (conflict hotspots)

Both lanes touch these. Follow the hotspot rule in `AGENTS.md` (pull right before editing, small edit, commit and push right after):

- `src/app/companion/*` (Phase P) — one view module per BU; the shell (`window.py`, `bridge.py`) changes only in BU223/BU224/BU229.
- `src/summarization/templates.py`, `src/app/templates_dialog.py` (Phase S) — BU231 first; then one BU at a time per file.
- `src/app/settings_dialog.py` — dialog shell only since BU273. A new Settings card/page goes in a new module in `src/app/settings/` (an existing page's mixin there for a small addition); never reformat other pages.
- `src/app/window.py`, `src/app/start_session_popover.py` — since BU273 `MainWindow` is a composition of mixins in `src/app/main_window/`; add new methods to the matching mixin (or a new one), keep edits to existing ones minimal.
- `src/storage/database.py` — schema migrations: bump `SCHEMA_VERSION` in a commit of its own, pushed immediately.
- `src/secrets.py`, `src/config.py`.
- Docs: `docs/current_state.md`, `docs/devlog.md`, `docs/features.md`, `docs/build_plan/index.md`, this file.

## Reference-matched UI refinement


- **[BU253 — Search across folders](BU253.md) (Lane B, Done; owner check pending):** explicit single/multiple-folder search and assistant scope.
- **[BU254 — Reference-matched desktop UI refinement](BU254.md) (Solo, 🟡, Done; owner check pending):**
  requires BU241–BU245, BU248 and BU252. Implements the selected editorial overview,
  quiet workspace, small icons and modern controls. Mandatory repeated real-widget
  screenshot review, high similarity gate and final owner visual approval.
  Two agent review passes at 93/100. Owner visual approval and native checks remain open.

- **[BU255 — Teal main workspace and shared-control refinement](BU255.md) (Solo, 🟡, Done):**
  selected `workspace-teal-v1.png` governs main workspace/shared-control refinements;
  preserves BU254 editorial overview and BU252 scope/capture/docking. Requires repeated
  real-widget review, >=90/100 rubric with category minimums, two fresh final passes
  including reopen/restart, and owner high-similarity approval. The owner approved local use through
  the normal launcher. Target PNG is local/
  ignored and must be included explicitly in future authorized publication.

## Owner-requested transcript repair

- **[BU257](BU257.md) — Transcript playback visibility and responsiveness repair (Lane A, Done, owner check pending):** shared player in both Transcript views, bounded saved-session rendering and drag/seek cleanup. Native listening, recording and cursor check pending.

- **[BU258](BU258.md) — Seek from audio to transcript (Lane A, Done, owner check pending):** waveform seeking highlights the timestamped chunk, with continuous transcript scrolling and larger typography.

## Owner-requested typography follow-up (2026-12-13)

- [BU261](BU261.md) — Normalize desktop UI typography to chat (Solo, 🟡).
  Done (owner check pending); requires BU260.

- **[BU262 — Session selector navigation and polished recent sessions](BU262.md) (Solo, Done; owner check pending):**
  the Chat header opens Sessions and empty search previews the five latest sessions.
  Suggestions follow the active UI typography and use session IDs for selection.
