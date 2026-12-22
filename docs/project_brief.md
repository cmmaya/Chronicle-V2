# Chronicle — Local-First Meeting & Lecture Memory

## Purpose
Desktop app that records meetings, calls and lectures without a bot joining, transcribes them on the
user's computer, and turns each **session** into searchable knowledge with a live AI assistant.

## Audience
- **Developers:** strong machines, value privacy and control (own keys, local models), use AI coding
  tools (Claude Code, Codex) that can read Chronicle through MCP.
- **Students:** lectures and classes, often on weaker laptops, need study material and low cost.
- Not targeted: enterprise/manager workflows (CRM sync, meeting bots, admin/SSO). Small groups (study
  groups, small project teams) are served by Chronicle Cloud sharing.

## Core Capabilities
- Record microphone and system audio (no bot), live transcript, speaker detection
- Screenshots placed on the session timeline, with AI descriptions and search
- Session documents (.txt/.md/.pdf/.docx) used as assistant context
- Summaries, live answers during the session, questions across one or all sessions with citations
- Upload audio or text transcripts as sessions
- Google Calendar: send due dates/events
- Roadmap (BU171–BU222): storage/performance optimisation and cloud transcription option; AI provider
  choice; MCP server; folders; notepad; templates; export/Notion; action items; study mode; calendar
  briefs; meeting detection; macOS/Linux; languages; optional Chronicle Cloud subscription; mobile app

User-facing feature list and settings: `docs/features.md`.

## Business Model
- **Free:** the whole local app, every setting, bring your own AI key or local model. No account needed.
- **Chronicle Cloud subscription** — charge for convenience and hosted services, never for local features:
  - **Plus:** Chronicle AI (no keys) + cloud transcription, with monthly quotas.
  - **Pro:** Plus + sync/backup, cloud storage, share links, shared folders, mobile app.
  - Student discount; monthly or yearly; prices to be set from measured costs (BU184, BU209 usage data).
- Later options: university/department licences, privacy-focused professional tier.
- Roadmap: Track C (BU206–BU218) and Track D mobile (BU219–BU222).

## Primary Workflow
start session → record (mic + system) → live transcript / live answers / screenshots / notes →
stop → summary, speakers, index → ask questions, export, study

## Product Principles
- **User-friendly first:** works with defaults; every feature reachable from the UI with clear labels;
  plain-language errors with a next step.
- **Personalisation in Settings:** any choice a user may want to change is a setting with a one-line
  explanation; advanced options under "Advanced"; per-session overrides where it makes sense.
- **Private by default:** audio, transcripts and screenshots stay local. Cloud use (AI calls, cloud
  transcription, sync, sharing, Notion) is opt-in and always visible in the UI.
- **Account optional:** signing out or cancelling never removes local data or local features.
- **Light on the machine:** never freeze the UI; heavy work runs in the background; users control disk
  and CPU use (compression, retention, processing modes).

## Architecture Principles
- SQLite (WAL) as source of truth; schema changes through SCHEMA_VERSION migrations with backup
- Local-first; data folder separate from install folder
- Timestamp synchronisation between transcript, screenshots, notes and speakers
- Modular: swappable engines behind small interfaces (transcription engine, AI provider)
- One shared transcription model per process, unloaded when idle

## Tech Stack
- UI: PySide6
- Audio: soundcard (loopback/system), sounddevice, webrtcvad; PyAV for decoding/encoding
- Transcription: NVIDIA Parakeet TDT 0.6B v3 via onnx-asr / onnxruntime (CPU); cloud engines planned
- Diarization: sherpa-onnx (pyannote segmentation + TitaNet embeddings)
- Search: SQLite FTS5 (BM25) + multilingual-e5-small embeddings (onnxruntime)
- AI: OpenRouter today; provider layer planned (OpenAI, Anthropic, Ollama/LM Studio)
- Calendar: Google Calendar API (OAuth desktop flow)
- Secrets: keyring (system credential store)
- Packaging: PyInstaller + Windows installer
- Chronicle Cloud (planned, `server/`): FastAPI, PostgreSQL, S3-compatible storage, merchant-of-record billing
- Mobile (planned, `mobile/`): React Native / Expo

## Critical Constraints
- Transcripts and screenshots are never uploaded to third-party note tools unless the user explicitly
  chooses to
- No network call for transcription when a local engine is selected
- Never delete user data without an explicit setting or confirmation (retention defaults to "forever")
- The server never stores transcripts, audio or screenshots unless the user enables sync or creates a
  share; AI and transcription proxies are pass-through
- Card details never touch Chronicle's app or server (hosted checkout only)
- Every user-facing BU updates `docs/features.md`
- Low Builder context; stateless Builder sessions
