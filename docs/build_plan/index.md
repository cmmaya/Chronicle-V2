# Build Plan Index

One row per Builder Unit. Status is read from each BU file; for older BUs whose file still says Pending, the devlog (docs/devlog.md, docs/archive_devlog.md) is used instead. BU171–BU205 are the current roadmap:
- **Track A — Optimisation** (BU171–BU184): storage, memory, compute, cloud transcription.
- **Track B — Features** (BU185–BU205): competitor parity and differentiation.
- **Track C — Chronicle Cloud** (BU206–BU218): **archived for the next phase** (owner decision, 2026-12-07). Files in `docs/build_plan/next_phase/`. BU213 (sync data model) was already Done and stays here.
- **Track D — Mobile** (BU219–BU222): **archived for the next phase**. Files in `docs/build_plan/next_phase/`.
- **Companion window and new UI** (BU223–BU230): **current priority** (owner, 2026-12-07) — roadmap Phase P.
- **One-click Enhance** (BU236): Enhance polishes notes (grammar, gaps, in-note instructions, image titles) with Undo; Enhance settings removed (owner, 2026-12-08) — roadmap Phase P, startable now.
- **Summary templates** (BU231–BU235): section-based templates, Settings → Summary, regenerate in the summary, screenshot context before the summary (owner, 2026-12-08) — roadmap Phase S.

**Execution order, parallel lanes and what needs the owner:** `docs/build_plan/roadmap.md`.
User-facing descriptions of every feature live in `docs/features.md`.

| BU | Name | Status | Depends On | Next |
|---|---|---|---|---|
| BU001 | App Bootstrap | Unverified (no devlog entry; likely superseded) | none | BU002 |
| BU002 | SQLite Storage | Unverified (no devlog entry; likely superseded) | BU001 | BU003 |
| BU003 | Audio Recording | Done (per devlog) | BU002 | BU004 |
| BU004 | Screenshot Capture | Done (per devlog) | BU002 | BU005 |
| BU005 | Parakeet Transcription | Done (per devlog) | BU003 | BU006 |
| BU006 | Session Management | Done (per devlog) | BU004 | BU007 |
| BU007 | Summary Generation | Done (per devlog) | BU006 | BU008 |
| BU008 | Refactor Audio Capture for Dual Sources | Done (per devlog) | BU006 | BU009 |
| BU009 | Implement Chunked Audio Recording | Done (per devlog) | BU008 | BU010 |
| BU010 | Implement System Audio Capture | Done (per devlog) | BU009 | BU011 |
| BU011 | Refactor Transcriber for Chunk-Based Processing | Done (per devlog) | BU010 | BU012 |
| BU012 | Fix Transcription Pipeline to Use Real Speech-to-Text Model | Done (per devlog) | --- | ** |
| BU013 | Display Past Sessions in UI | Done (per devlog) | None | BU014 |
| BU014 | Add Session Status to UI | Done (per devlog) | BU013 | BU015 |
| BU015 | Trigger Transcription from UI | Done (per devlog) | BU014 | BU016 |
| BU016 | Configure Summarization Agent | Done (per devlog) | None | BU017 |
| BU017 | Trigger Summarization from UI | Done (per devlog) | BU015 | BU018 |
| BU018 | Display Summary in UI | Done (per devlog) | BU017 | BU019 |
| BU019 | Screenshot Button in UI | Done (per devlog) | None | BU020 |
| BU020 | Display Screenshots in UI | Done (per devlog) | BU019 | None |
| BU021 | Add Global Hotkey Library | Unverified (no devlog entry; likely superseded) | BU019 | BU022 |
| BU022 | Integrate Global Hotkey for Interactive Snipping | Unverified (no devlog entry; likely superseded) | BU021 | None |
| BU023 | Implement Overlapping Audio Chunking | Done (per devlog) | none | BU024 |
| BU024 | Add Transcription Deduplication and Context | Done (per devlog) | BU023 | BU025 |
| BU025 | Integrate WebRTC VAD | Unverified (no devlog entry; likely superseded) | BU023 | None |
| BU026 | VAD Integration | Done (per devlog) | BU025 | BU027 |
| BU027 | Live Transcription Callback | Done (per devlog) | BU026 | BU028 |
| BU028 | Real-time Transcription in SessionManager | Done (per devlog) | BU027 | BU029 |
| BU029 | Display Live Transcriptions in UI | Done (per devlog) | BU028 (live transcription saves to database) | BU030 |
| BU030 | UI Layout for Live Transcriptions | Done (per devlog) | none | BU031 |
| BU031 | Live Transcription Checkbox | Done (per devlog) | BU030 | BU032 |
| BU032 | Live Transcription Display | Done (per devlog) | BU029 | BU033 |
| BU033 | Filtering Transcriptions | Done (per devlog) | BU032 | none |
| BU034 | Assistant Conversation Storage | Done | none | BU035 |
| BU035 | Assistant Agent Options Config | Done (per devlog) | BU034 | BU036 |
| BU036 | Assistant OpenRouter Client | Done (per devlog) | BU035 | BU037 |
| BU037 | Assistant Context Models | Done (per devlog) | BU034 | BU038 |
| BU038 | Single Session Assistant Retrieval | Done (per devlog) | BU037 | BU039 |
| BU039 | Assistant Database Search Methods | Done (per devlog) | BU034 | BU040 |
| BU040 | Assistant Session Resolver | Done | BU037 | BU041 |
| BU041 | Whitelisted Assistant Retrieval Tools | Done | BU038 | BU042 |
| BU042 | Assistant Answer Service | Done | BU036 | BU043 |
| BU043 | Assistant UI Panel Skeleton | Done (per devlog) | BU035 | BU044 |
| BU044 | Wire Assistant Ask Action | Done (per devlog) | BU042 | BU045 |
| BU045 | Assistant Clarification Flow UI | Done (per devlog) | BU040 | BU046 |
| BU046 | Detachable Assistant Chat | Unverified (no devlog entry; likely superseded) | BU043 | BU047 |
| BU047 | Past Assistant Conversations UI | Unverified (no devlog entry; likely superseded) | BU034 | none |
| BU048 | Session-Scoped Conversation Persistence | Done (per devlog) | none | BU049 |
| BU049 | Assistant Context Loader | Done | BU048 | BU050 |
| BU050-1 | New Chat Button | Done | BU050 (already implemented conversation persistence) | None |
| BU050 | Assistant Conversation Writeback | Done (per devlog) | BU048 | BU051 |
| BU051 | Automatic Summary Setting | Done (per devlog) | none | BU052 |
| BU052 | Auto Summary Toggle Button | Done (per devlog) | BU051 | BU053 |
| BU053 | Auto Summary On Stop | Done (per devlog) | BU051 | BU054 |
| BU054 | Assistant Model Setting | Done (per devlog) | none | BU055 |
| BU055 | Model Selector UI | Done (per devlog) | BU054 | BU056 |
| BU056 | Apply Selected Model To AI Calls | Done (per devlog) | BU054 | BU057 |
| BU057 | Screenshot AI Context Field | Done (per devlog) | none | BU058 |
| BU058 | Screenshot Context Generator | Done (per devlog) | BU057 | BU059 |
| BU059 | Screenshot Context Button | Done (per devlog) | BU057 | BU060 |
| BU060 | Pause Resume Session Lifecycle | Done (per devlog) | none | BU061 |
| BU061 | Pause Button UI | Done (per devlog) | BU060 | BU062 |
| BU062 | Home Layout Shell | Done (per devlog) | none | BU063 |
| BU063 | Session Search Combobox | Done (per devlog) | BU062 | BU064 |
| BU064 | All Sessions Dropdown Arrow | Unverified (no devlog entry; likely superseded) | BU063 | BU065 |
| BU065 | Selected Session Scope Label | Done (per devlog) | BU063 | BU066 |
| BU066 | Session Action Icon Row | Done (per devlog) | --- | BU067 |
| BU067 | Play Stop Icon Wiring | Unverified (no devlog entry; likely superseded) | BU066 | BU068 |
| BU068 | Screenshot Icon Wiring | Unverified (no devlog entry; likely superseded) | BU066 | BU069 |
| BU069 | Viewer Icon Wiring | Unverified (no devlog entry; likely superseded) | BU066 | BU070 |
| BU070 | Ongoing Session Split View | Unverified (no devlog entry; likely superseded) | BU062 | none |
| BU071 | Create RAG Metadata Schema | Done (per devlog) | none | BU072 |
| BU072 | Add RAG Source Upsert Helpers | Done (per devlog) | BU071 | BU073 |
| BU073 | Add RAG FTS Rebuild | Done (per devlog) | BU072 | BU074 |
| BU074 | Add Unified FTS Search | Done (per devlog) | BU073 | BU075 |
| BU075 | Expose Unified Search Tool | Done (per devlog) | BU074 | BU076 |
| BU076 | Create RAG Result Models | Done (per devlog) | BU075 | BU077 |
| BU077 | Add Current Session FTS Retrieval | Done (per devlog) | BU076 | BU078 |
| BU078 | Replace Current Session Context Path | Done (per devlog) | BU077 | BU079 |
| BU079 | Add Any Session Context Builder | Done (per devlog) | BU075 | BU080 |
| BU080 | Wire Any Session Service Retrieval | Done | BU079 | BU081 |
| BU081 | Improve Session Resolver Search Terms | Done (per devlog) | BU074 | BU082 |
| BU082 | Tighten Chronicle Assistant Prompt | Done (per devlog) | BU080 | BU083 |
| BU083 | Add Retrieval Tests | Done | BU080 | BU084 |
| BU084 | Add Local Embedding Schema Placeholder | Done (per devlog) | BU083 | none |
| BU085 | Implement RAG Content Indexing | Done (per devlog) | BU084 | - BU086 - (Optional) Add UI element to trigger re-indexing for a session. |
| BU086 | Fix RAG FTS MATCH Clause | Done (per devlog) | BU085 | BU087 |
| BU087 | Timestamp-Preserving Transcript Chunking | Done | BU085 | BU088 |
| BU088 | Scope Mode Indicator And Specific Session Rename | Done | none | BU089 |
| BU089 | Session Router For Any Session | Done | BU086 | BU090 |
| BU090 | Assistant Answer Contract And Scope Handoff | Done | BU088 | BU091 |
| BU091 | Embedding Backfill And Incremental Reindex | Done | BU087 | none |
| BU092 | Scope Switch Offer Decision And Payload | Done | BU089 | BU093 |
| BU093 | In-Chat Scope Switch Prompt | Done | BU092 | none |
| BU094 | Session Router Coverage And Scoring Repair | Unverified (no devlog entry; likely superseded) | BU089 | none |
| BU095 | System Audio Capture Supervisor And Watchdog | Done | none | none |
| BU096 | Delete Past Conversation From Sidebar (Right-Click) | Done | none (BU047 / BU048 already shipped the sidebar list and conversation persistence) | none |
| BU097 | Keyword Search For Transcripts And Conversations | Done | none (BU047 shipped the conversations sidebar; `search_transcripts` shipped | BU098 |
| BU098 | Active Pane Focus Model | Done | none | BU099 |
| BU099 | In-Pane Find Bar (Ctrl+F) With Match Navigation | Done | BU098 (active-pane focus model) | none |
| BU100 | Collapsible Sectioned Summary View | Done | none | none |
| BU101 | Transcript Download Button | Done | none | none |
| BU102 | Resume Stopped Session From All Sessions | Done | BU060 | none |
| BU103 | Grouped Live Transcript Bubbles | Done | none | none |
| BU104 | Upload Audio File As Session | Done | none | none |
| BU105 | Performance, Memory, and Threading Rework | Done | none | none |
| BU106 | Screenshot Preliminary Description And Metadata Optimization | Done | none | BU107 |
| BU107 | Two-Tier Screenshot Search Engine | Done | BU106 | BU108 |
| BU108 | Screenshot-Aware Specific Session Answers | Done | BU107 | BU109 |
| BU109 | Screenshot Viewer Window | Done | BU106 | BU110 |
| BU110 | Screenshot Extras: Visible-Text Search, Live-Session Viewing, Capture Hotkey | Done | BU109 | none |
| BU111 | Structured Transcript Records And Detached Bubble Grouping | Done | none | BU112 |
| BU112 | Detached Window Two-Column Layout And Transcript Polish | Done | BU111 | BU113 |
| BU113 | Manual Chunk Selection And Answer From Context Menu | Done | BU111 | BU114 |
| BU114 | Question Detection Service | Done | BU111 | BU115 |
| BU115 | Auto Mode Controls And Detected-Question Cards | Done | BU113 | BU116 |
| BU116 | Concise Answers And Two Answer Modes | Done | BU115 | BU117 |
| BU117 | Reference .txt File As An Answer Source | Done | BU116 | none |
| BU118 | Mic And System Audio Mute Toggles | Done | none | none |
| BU119 | Persisted UI State And A Safe Preferences File | Done | BU118 | none |
| BU120 | Dependency Audit And Clean Requirements | Done | none | BU121 |
| BU121 | App Paths: Separate Install Folder From User Data | Done | none | BU122 |
| BU122 | API Key In The Windows Credential Store | Done | BU121 | BU123 |
| BU123 | Model Manager: Check, Download And Verify Models | Done | BU121 | BU124 |
| BU124 | First-Run Setup Wizard Before The Main Window | Done | BU121, BU122, BU123 | BU125 |
| BU125 | Windowed-App Hardening: Log File, Crash Dialog, Single Instance | Done | BU121 | BU126 |
| BU126 | PyInstaller Build Of A Standalone App Folder | Done | BU120, BU121, BU125 | BU127 |
| BU127 | Windows Installer With A Choosable Install Folder | Done | BU124, BU126 | none |
| BU128 | Settings Pop-Up Window | Done | BU119 (persisted preferences), BU122 (API key store) | none |
| BU129 | Machine-Readable Calendar Date In Due Dates Entries | Done | none | BU130 |
| BU130 | Google Account Sign-In (OAuth Desktop Flow) | Done | BU121 (app paths), BU122 (credential store) | BU131 |
| BU131 | Calendar Page In The Settings Pop-Up | Done | BU128 (Settings pop-up), BU130 (Google sign-in) | BU132 |
| BU132 | Calendar Event Service And Sent-Event Tracking | Done | BU129 (`DueDateEntry`), BU130 (access token) | BU133 |
| BU133 | "Send To Calendar" Button And Event Dialog | Done | BU129, BU131, BU132 | none |
| BU134 | Session Origin Flag For Inserted Transcripts | Done | none | BU135 |
| BU135 | Text Transcript File Parser | Done | none | BU136 |
| BU136 | BU136 | Done | BU134, BU135 | BU137 |
| BU137 | "Upload Transcript" Button In All Sessions | Done | BU136 | BU138 |
| BU138 | Inserted Transcript View In The Main Transcripts Panel | Done | BU137 | BU139 |
| BU139 | Inserted Transcript Mode In The Detached Window | Done | BU138 | BU140 |
| BU140 | "Text" Label For Inserted Transcripts In Assistant Context | Done | BU134 | none |
| BU141 | Live-Aware Transcript Retrieval | Done | none | BU142 |
| BU142 | Chronological, Timestamped Session Evidence | Done | BU141 | BU143 |
| BU143 | Search Terms: Stop Words, Stems, Follow-Ups | Done | BU141 | none |
| BU144 | Whole Transcript For Specific Session Questions | Done | BU141 | none |
| BU145 | No-Document Prompt Baseline | Done | none | BU146 |
| BU146 | Session Documents Table | Done | none | BU147 |
| BU147 | Document Text Extraction (.txt, .md, .pdf, .docx) | Done | none | BU148 |
| BU148 | Session Documents Pop-Up From The All Sessions Menu | Done | BU146 | BU149 |
| BU149 | Session Documents In Specific Session Prompts | Done | BU145 | BU150 |
| BU150 | Document Badge On Chat Answers And A Documents Indicator | Done | BU148 | BU151 |
| BU151 | Detached Window On Session Documents (Replaces The BU117 Attachment) | Done | BU145 | none |
| BU152 | Any Session Context For Unsummarized (Uploaded Audio) Sessions | Done | BU143 | none |
| BU153 | Theme Engine: Style Tokens Beyond Colour | Done | BU129 | BU154 |
| BU154 | Monochrome Palette | Done | BU153 | BU155 |
| BU155 | Line Icon Set | Done | BU153 | BU156 |
| BU156 | Core Widgets | Done | BU153, BU154 | BU157 |
| BU157 | Main Window Layout | Done | BU155, BU156 | BU158 |
| BU158 | Secondary Windows | Done | BU156 | BU159 |
| BU159 | Dialogs | Done | BU156 | BU160 |
| BU160 | Visual QA | Done | BU157, BU158, BU159 | none |
| BU161 | Any Session Archive Search For Rare Words And Centred Excerpts | Done | BU089, BU152 | none |
| BU162 | Diarization Runtime And Models | Done | none | BU163 |
| BU163 | Diarization Engine | Done | BU162 | BU164 |
| BU164 | Speaker Transcript Storage | Done | none | BU165 |
| BU165 | Diarization Job | Done | BU163, BU164 | BU166 |
| BU166 | Enable / Disable Diarization In The Session Menu | Done | BU165 | BU167 |
| BU167 | Diarization Progress Bar On The Session Card | Done | BU165 | BU168 |
| BU168 | Speaker-Labelled Transcript View | Done | BU164 | BU169 |
| BU169 | Speakers In Assistant Context | Done | BU165, BU168 | BU170 |
| BU170 | Diarization Visual And Real-Session QA | In Progress | BU166, BU167, BU168, BU169 | none |
| BU171 | Storage & Performance Settings Page | Done | BU160 | BU172 |
| BU172 | Compress Session Audio After Recording | Done | BU171 | BU173 |
| BU173 | Use Compressed Audio Everywhere | Done | BU172 | BU174 |
| BU174 | Audio Retention Setting | Done | BU173 | BU175 |
| BU175 | Storage Breakdown And Clean-Up Actions | Done (owner check pending) | BU174 | BU176 |
| BU176 | Lighter Screenshots | Done | BU171 | BU177 |
| BU177 | Transcription Engine Interface | Done | BU105 | BU178 |
| BU178 | Cloud Transcription Engines | Done (owner check pending) | BU177 | BU179 |
| BU179 | Transcription Settings And Privacy Notice | Done (owner check pending) | BU171, BU178 | BU180 |
| BU180 | Processing Modes: Live, Light, Or After The Meeting | Done (owner check pending) | BU173, BU179 | BU181 |
| BU181 | Hardware Check And Recommended Setup | Done (owner check pending) | BU180 | BU182 |
| BU182 | Low-Resource Tuning | Done (owner check pending) | BU181 | BU183 |
| BU183 | GPU Acceleration | Done (owner check pending) | BU177, BU181 | BU184 |
| BU184 | Resource Benchmark | Done | BU182 | BU185 |
| BU185 | AI Provider Layer | Done (owner check pending) | BU122 | BU186 |
| BU186 | AI Provider Settings | Done (owner check pending) | BU185 | BU187 |
| BU187 | MCP Server: Let Coding Agents Read Your Sessions | Done | BU185 | BU188 |
| BU188 | Connect To Claude Code / Codex Settings Page | Done (owner check pending) | BU186, BU187 | BU189 |
| BU189 | Folders And Tags (Data Model) | Done | BU105 | BU190 |
| BU190 | Folders In The Interface And Folder-Wide Questions | Done (owner check pending) | BU189 | BU191 |
| BU191 | Live Notepad | Done (owner check pending) | BU157 | BU192 |
| BU192 | Enhance My Notes | Done (owner check pending) | BU185, BU191 | BU193 |
| BU193 | Custom Templates | Done (owner check pending) | BU189 | BU194 |
| BU194 | Export Sessions | Done (owner check pending) | BU157 | BU195 |
| BU195 | Send To Notion | Pending | BU194 | BU196 |
| BU196 | Name The Speakers | Done | BU169 | BU197 |
| BU197 | Remember Voices Across Sessions | Done (owner check pending) | BU196 | BU198 |
| BU198 | Action Items | Done (owner check pending) | BU185 | BU199 |
| BU199 | Study Mode | Done (owner check pending) | BU190, BU193 | BU200 |
| BU200 | Read The Calendar To Prepare Sessions | Done (owner check pending) | BU189 | BU201 |
| BU201 | Pre-Meeting Briefs | Done (owner check pending) | BU198, BU200 | BU202 |
| BU202 | Detect Meetings Automatically | Done (owner check pending) | BU200 | BU203 |
| BU203 | macOS And Linux Audio Capture | Pending | BU095 | BU204 |
| BU204 | macOS And Linux Hotkeys, Keychain And Installers | Pending | BU203 | BU205 |
| BU205 | Languages And Mixed-Language Sessions | Done (owner check pending) | BU177, BU185 | BU206 |
| BU206 | Cloud Backend Foundation | Archived — Next Phase | BU185 | BU207 |
| BU207 | Accounts And Sign-In | Archived — Next Phase | BU206 | BU208 |
| BU208 | Subscriptions And Billing | Archived — Next Phase | BU207 | BU209 |
| BU209 | Plan And Usage In Settings | Archived — Next Phase | BU208 | BU210 |
| BU210 | Chronicle AI Proxy | Archived — Next Phase | BU208 | BU211 |
| BU211 | "Chronicle AI" Provider In The App | Archived — Next Phase | BU186, BU210 | BU212 |
| BU212 | Chronicle Cloud Transcription | Archived — Next Phase | BU178, BU208 | BU213 |
| BU213 | Sync Data Model (Desktop) | Done | BU189 | BU214 |
| BU214 | Cloud Storage And Sync | Archived — Next Phase | BU213 | BU215 |
| BU215 | Data Controls: Export, Delete, Region | Archived — Next Phase | BU214 | BU216 |
| BU216 | Share Links | Archived — Next Phase | BU194, BU208 | BU217 |
| BU217 | Web Viewer For Shared Sessions | Archived — Next Phase | BU216 | BU218 |
| BU218 | Shared Folders | Archived — Next Phase | BU214, BU216 | BU219 |
| BU219 | Mobile App Foundation | Archived — Next Phase | BU214 | BU220 |
| BU220 | Mobile Recording And Upload | Archived — Next Phase | BU212, BU219 | BU221 |
| BU221 | Mobile Assistant, Notes And Study | Archived — Next Phase | BU199, BU210, BU219 | BU222 |
| BU222 | Mobile Reminders And Briefs | Archived — Next Phase | BU201, BU219 | None |
| BU223 | Companion Window Shell | Done (owner check pending) | BU191, BU192 | BU224 |
| BU224 | Companion-First Flow | Done (owner check pending) | BU223 | BU226 |
| BU225 | Companion Transcript View: Explain And Auto-Answer | Done (owner check pending) | BU223 | BU227 |
| BU226 | Companion Notes View With Enhance | Done (owner check pending) | BU223 | BU228 |
| BU227 | Companion Chat View | Done (owner check pending) | BU223 | BU228 |
| BU228 | Custom Answer Modes | Done (owner check pending) | BU227 | BU229 |
| BU229 | Corporate Design System And Companion Restyle | Superseded by UI/UX track | BU223–BU227 | BU230 |
| BU230 | Corporate Restyle Of The Main Window, Settings And Dialogs | Superseded by UI/UX track | BU229 | None |
| BU231 | Templates Made Of Sections | Done | BU193 | BU232 |
| BU232 | Template Editor With Section Rows | Done (owner check pending) | BU231 | BU233 |
| BU233 | Settings → Summary Page | Done (owner check pending) | BU232 | BU235 |
| BU234 | Switch Template And Regenerate In The Summary | Done (owner check pending) | BU231 | None |
| BU235 | Describe Screenshots Before The Summary | Done (owner check pending) | BU231, BU233 | None |
| BU236 | One-Click Enhance: Polish Notes Without Changing Them | Done (owner check pending) | BU192, BU226 | None |
| BU237 | Remove The Old Transcripts Window | Done (owner check pending) | BU224, BU225 | None |
| BU238 | Each Section Chooses Its Context | Done (owner check pending) | BU231, BU232, BU233, BU235 | None |

## UI/UX — Desktop redesign

| BU | Name | Status | Required | Blocks |
|---|---|---|---|---|
| [BU239](BU239.md) | Choose the Chat home theme | Done | None | BU240 |
| [BU240](BU240.md) | Choose the session overview layout | Done | BU239 | BU241 |
| [BU241](BU241.md) | Shared desktop design system | Done (owner check pending) | BU240 | BU242, BU248 |
| [BU242](BU242.md) | Chat home and workspace navigation | Done (owner check pending) | BU241 | BU243, BU244 |
| [BU243](BU243.md) | Dock Chat, Notes and Transcript | Done (owner check pending) | BU242 | BU245, BU249 |
| [BU244](BU244.md) | Sessions explorer and search | Done (owner check pending) | BU242 | BU245 |
| [BU245](BU245.md) | Session overview and focused views | Done (owner check pending) | BU243, BU244 | BU246, BU249 |
| [BU246](BU246.md) | Prepare calendar sessions and reuse on record | Done (owner check pending) | BU245 | BU247 |
| [BU247](BU247.md) | Connected agenda and five-minute reminder | Done (owner check pending, Outlook not done) | BU246, BU200 | None |
| [BU248](BU248.md) | Simplify Settings and modal editing | Done (owner check pending) | BU241 | BU249 |
| [BU249](BU249.md) | Recording responsiveness and motion audit | Pending | BU243, BU245, BU248 | None |

## Later desktop — after the redesign

| BU | Name | Status | Required | Blocks |
|---|---|---|---|---|
| [BU250](BU250.md) | Local session audio playback | Done (owner check pending) | BU173, BU245, BU249 | None |
| [BU251](BU251.md) | Add documents to the companion's session | Done (owner check pending) | BU148, BU241, BU248 | None |

## Owner interface corrections

| BU | Name | Status | Required | Blocks |
|---|---|---|---|---|
| [BU252](BU252.md) | Owner interface corrections | Done (owner check pending) | BU243, BU248 | None |

| [BU253](BU253.md) | Search across folders | Done (owner check pending) | BU252 | None |

| [BU254](BU254.md) | Reference-matched desktop UI refinement | Done (owner check pending) | BU241, BU242, BU243, BU244, BU245, BU248, BU252 | None |

| [BU255](BU255.md) | Teal main workspace and shared-control refinement | Done | BU241, BU242, BU243, BU244, BU245, BU248, BU252 | None |

| [BU256](BU256.md) | Bound OpenRouter request credit reservations | Done (owner check pending) | BU185 | None |

| [BU257](BU257.md) | Transcript playback visibility and responsiveness repair | Done (owner check pending) | BU250, BU243, BU245 | None |

| [BU258](BU258.md) | Seek from audio to transcript | Done (owner check pending) | BU257, BU250 | None |

| [BU259](BU259.md) | Compact chat bubbles and sent-time hover | Done (owner check pending) | BU242, BU255 (local styling) | None |

| [BU260](BU260.md) | Editorial chat typography and structured evidence styling | Done (owner check pending) | BU259, BU228 | None |

| [BU261](BU261.md) | Normalize desktop UI typography to chat | Done (owner check pending) | BU260 | None |

| [BU263](BU263.md) | Remove redundant workspace labels | Done (owner check pending) | BU243 | None |

| [BU262](BU262.md) | Session selector navigation and polished recent sessions | Done (owner check pending) | BU255 (local), BU261 when available | None |

| [BU264](BU264.md) | Preserve answer presentation on chat reload | Done (owner check pending) | BU260 | None |
| [BU265](BU265.md) | Agenda event cards under the Chat composer | Done (owner check pending) | BU247, BU201 | None |
| [BU266](BU266.md) | Auto-folder meetings and the "Last meetings" summary | In Progress (Lane B) | BU247, BU246, BU231, BU234, BU190, BU277 | None |
| [BU267](BU267.md) | Folders become Projects: documents, calendar assignment, overview | Pending (initial idea, re-plan at kickoff) | BU190, BU253, BU265, BU246 | None |
| [BU268](BU268.md) | Faster, steerable auto-answer with concise answers | Pending | BU225, BU237, BU228, BU260 | None |
| [BU269](BU269.md) | One preferences module with safe, atomic writes | Done | None | None |
| [BU270](BU270.md) | Shared AI completion and JSON-reply parsing | Done | None | None |
| [BU271](BU271.md) | Repo hygiene, dead code and silent errors | Done | None | None |
| [BU272](BU272.md) | Split window.py, part 1: helper classes and mixins | Done | BU269 | None |
| [BU273](BU273.md) | Split window.py, part 2, and settings_dialog.py into cards | Done | BU272 | None |
| [BU274](BU274.md) | One styling system | Done (owner check pending) | BU273 | None |
| [BU275](BU275.md) | Docs diet and code map | Done | None | BU277 |
| [BU276](BU276.md) | Repeatable verification for Builder Units | Done | BU275 | BU277 |
| [BU277](BU277.md) | Reproducible desktop test-suite baseline | Done | BU275, BU276 | BU266, BU274 owner check |
| [BU278](BU278.md) | Apple-inspired visual polish | Done (owner check pending) | BU274 | None |
