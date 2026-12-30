# Chronicle — Features

What Chronicle does, from the user's point of view, and where each choice lives in Settings.
Every BU that adds or changes a user-facing feature must update this file.

Status legend: **Available** = shipped · **In progress** = being built · **Planned** = on the roadmap (BU number in brackets).

## Who Chronicle is for

Chronicle is a local-first desktop app for people who work on their own machine — mainly **developers** and **students**.
It records meetings, calls and lectures without a bot joining, transcribes them on the computer, and turns each
**session** into searchable knowledge with a live AI assistant.

Design rules for every feature:

- **Works out of the box.** Sensible defaults; no configuration needed to record a first session.
- **Personalisation lives in Settings.** Any choice a user might reasonably want to change is exposed there, with a
  one-line explanation. Advanced options are grouped under "Advanced".
- **Plain language.** Errors say what happened and what to do next.
- **Private by default.** Audio, transcripts and screenshots stay on the computer. Anything sent to a cloud service is
  opt-in and visibly indicated.

---

## Settings and template editing (BU248)

**Available, owner desktop check pending.** Settings opens over your current
workspace. Choose **Save** or press **Ctrl+S** to apply your preference edits.
**Close**, **Escape** and clicking the dimmed area dismiss the editor. If you
have changes, choose **Save**, **Discard** or **Keep editing**. Hover over a
setting or focus its **?** button and press **Space** for its explanation.

**Recording** contains transcription, processing modes and speaker choices.
**Library** contains folders, the Sessions layout, Notes, study, export and
action item defaults. **Storage** contains disk use, cleanup and background
work. **Summaries** contains automatic summaries and templates. An open
template has its own **Save** and follows the same dismissal rules. The
**Set default now** buttons apply template defaults independently. Other
explicit actions, including saving a credential, connecting an account or
confirming cleanup, take effect when you perform them.

## Main workspace navigation (BU242–BU244)

**Available, owner desktop check pending.** Top-left **Chat / Sessions** switches
between your conversation and a session list. Returning to Chat keeps the same
conversation, unsent question, reading position and pane split. **Open** loads the
selected session without redirecting the companion's live recording. Existing
session actions and audio/transcript import tools remain available.

Chat home has **Record**, **Import**, **Search sessions** and **Study a folder**
shortcuts. Settings → General → **Chat home name** and **Chat home greeting** edit
the greeting; leave the name blank for a neutral “Hi”. These stay on this device.
The compact **Scope** picker offers **Current session**, **Any session** and
**Choose folders…**. Select one or more folders to limit the assistant's evidence
to those sessions. Scope shows the folder names. **Clear** returns to **Any session**.
Reopening a saved conversation restores its session scope; revisiting
chats keeps their unsent drafts and reading positions during the current app run.
All saved conversations remain in the sidebar, with the selected session's first.
The sidebar shows recording state, session name and elapsed time in both workspaces;
browsing older sessions does not redirect the companion or interrupt capture.

**Pre-meeting briefs (BU201, owner check pending).** Before a meeting or
class, Chronicle looks for what happened last time: past sessions with the
same people (attendees saved on a session prepared from the calendar), in the
folder the event goes to, or with a similar title ("Calculus II – Week 4"
matches "Calculus II week 3"). The New Session pop-up and the calendar
reminder show those sessions, their open action items and the unanswered
questions from their summaries, with **Open last session**. With no related
session nothing is shown. Settings → Calendar → **Pre-meeting briefs**: on/off,
how many minutes before the event to remind you (default 5), how many past
sessions to include (default 3). Works offline.

**Up next cards and five-minute reminder (BU247, BU265, owner check pending).**
Under the Chat home composer, an **UP NEXT** row shows up to 4 cards for your
next Google Calendar events: the one happening now first, then the next ones in
time order. Each card shows the day and time ("Today 14:00", "All day · Wed 16")
and the title, plus **Now**, **Prepared** or **Recorded**. Click a card (or press
Enter/Space on it) to prepare the event, or to open it once prepared or
recorded. An event running now also shows **Start**, which records a session
named after it (while something is recording it says **Already recording**).
On a narrow window the row shows 3, then 2 cards. The round arrow at the end of
the row opens the full list of the next 7 days, grouped by day with only days
that have events; all-day events say "All day"; click a row to prepare or open
it. Five minutes before each event a desktop notification from your system says
"“Title” starts in 5 min"; click it to prepare the session (a moved folder can be
undone from the banner that then appears). It appears once per event. Turn off
Settings → Calendar → **Show event reminders as desktop notifications**, or use a
system without a tray, and it shows as a banner at the top of the window with
**Prepare** and **Dismiss** instead. Works offline from the saved calendar cache; cancelled copies
("Canceled: …") are hidden. Uses the calendars chosen in Settings → Calendar;
turning off "Read my calendar" hides it. Outlook is not available yet.

**Calendar session preparation (BU246, owner check pending).** On a Chat agenda
event, **Prepare session** opens a local session with the event name and
description. Add meeting files in the overview's **Documents** view. **Record
this session** in the overview or the event's recording action records into that session, with the
same files after a restart or a retry. Quick start on an unprepared event uses
its name. Recurring occurrences and different connected accounts have separate
sessions. Browsing events creates no sessions. Connecting accounts and loading
the real agenda require BU247.

**Sessions explorer (BU244, owner check pending).** **List / Cards** share the
same left folder explorer. **All sessions** includes unfiled sessions; named
folders filter in place and there is no Unfiled sidebar row. Search session
names and choose **All statuses / Transcribed / Summarized**. The active recording
(or paused recording) appears first only when it matches, followed by date newest
first. **Search content…** searches transcripts, summaries and chats. Use
**Choose folders…** to restrict it to one or more folders, including chats
linked to their sessions. Search content and Chat share the active folder
selection. **Clear folder filter** returns both to the whole library.
Folder filters are temporary. Renaming a folder updates its name, and
empty or deleted folders contribute no results.

Layout is remembered and editable in Settings → Library → **Sessions layout**.
Switching Chat/Sessions retains browsing filters and scroll; returning after
opening a session resets folder/name/status/tag/selection/scroll, retaining layout.
Each result's **•••** keeps processing, rename, resume, delete confirmation,
export, documents, screenshots, summary, action items, study, tags and folder
moves. Tag chips filter results; **Clear tag** removes that filter. **Import…**
adds audio or a transcript. **Folder tools…** manages/exports/studies folders and
opens action items across sessions. Folders support drag/drop and context menus.

**Dock reading panes (BU243, owner check pending).** Each pane has **Chat / Notes /
Transcript** tabs. Use any pair, including Notes + Transcript. Drag a tab to an
outer left/right edge for a compact session pane beside Chat, inward for equal
widths, or to the top to merge full width. A preview appears before release;
**Escape** cancels the drag. Resize the divider directly. Keyboard users can
select tabs with arrows and open each pane's **Layout** menu for full width,
equal left/right or compact left/right arrangements. Settings → Library →
**Workspace layout** explains and opens these controls.

The same 48 px Scope toolbar stays above all layouts. Chat shows the session title
above the smaller conversation name. Notes and Transcript require a selected
session: clearing Scope returns to full-width cross-session Chat, then selecting
a session restores the previous split. Changing session updates both reading
panes. Browsing notes stays independent of live companion recording; when both
windows edit the same session their text stays synchronized and saves in order.
Light/Dark reading areas stay neutral, and answers use the available pane width.

**Saved session audio (BU250, owner check pending).** Select a finished session
and open **Transcript** in the main workspace, or expand **Transcript** from the
session overview. Both views have **Play**, **Pause**, elapsed and total time,
a waveform showing played audio, and a **▶** next to transcript timestamps.
Click or drag on the waveform to seek, or focus it and use the arrow keys.
Each seek scrolls to and highlights the matching timestamped chunk. If you
seek in a gap, the closest chunk is highlighted and playback stays at the
chosen position. You can seek while paused.
Playback runs offline through the system default speakers or headset, keeps the
microphone and computer audio aligned through gaps, and stops when you leave
the view. Playback is available after an active or paused recording ends.
Settings → Recording → **Playback speed** sets the default (1×). The player can
change speed for the current view.

**Long saved transcripts (BU258, owner check pending).** Scroll through the
session in either Transcript view. Ordinary playback leaves your reading
position in place. In the main Transcript pane, Find jumps to matches across
the session and Download includes the full transcript.

## 1. Recording sessions

| Feature | Status | Notes / Settings |
|---|---|---|
| Record microphone and computer audio at the same time, no meeting bot | Available | Settings → Recording (speech threshold and noise filter aggressiveness) |
| Mute either source during a session (both start on at every launch) | Available | Recording bar |
| Start-session pop-up (name, options) | Available | |
| Companion window: one small window beside your call with the live session | Available (BU223, owner check pending) | Open it with **Ctrl+Shift+K**, the detach buttons on the main window's Transcription and Assistant views, or the tray menu. It opens docked to the right edge of the screen (about 420×760, resizable, remembers where you left it). Top left: **Start** records right away with an automatic name and your Settings defaults (no pop-up); while recording it turns red and shows the elapsed time, and a click stops (finishing runs in the background). **Home** opens the main window; the pin keeps the companion on top. The session name is the large title and the window title, with the date and start time on the line below (e.g. "Mon 7 Dec 2026 · 13:55"); double-click the title to rename. A chip shows the folder, if any. The body shows **Notes** (default), **Transcript** or **Chat**, picked with the switcher at the top left; **Ask anything** at the bottom sends a question to Chat (Enter asks, Shift+Enter adds a line; the box starts one line high and grows up to five, then scrolls). Closing it while recording asks whether to keep recording in the background (the default) or stop. The three views are being filled in by BU225–BU227. Settings → General → **Companion window**: keep on top (default off). |
| Custom answer modes | Available (BU228, owner check pending) | Settings → AI & assistants → **Answer modes**: a list of modes with **Add**, **Duplicate**, **Delete**, **Reset** (built-ins) and drag to reorder. Each mode has a name (shown in the answer box's list), instructions (how to answer, in your own words), sources (session transcript · session documents & notes · general knowledge; unchecked ones are left out of the question), and an optional model ("Default model": the model set on the AI page; a model picked here overrides it, per-feature ones included, for that mode's answers only). How long to answer is part of the instructions. **Use for auto-answers** picks the mode spoken questions are answered with. **Try it** asks a sample question about your last session. The built-ins are the assistants - Research Helper, Chronicle Assistant, Concise Helper - with their full instructions shown and editable (Reset restores them); any of them can be deleted, as long as one mode is left. This list is the answer box's dropdown in the main window (and its detached window) and the companion's ask-box arrow; the choice is shared. The old "Transcripts" and "General" modes are removed (your own modes are kept); auto-answers default to Concise Helper. |
| Companion Chat: ask about the live session | Available (BU227, reworked 2026-12-07, owner check pending) | In the companion, switch to **Chat** (or type in **Ask anything**). Answers stream in, newest at the bottom, always about this session. The small **▲** arrow inside the Ask anything box picks who answers: **Chronicle Assistant**, **Concise Helper** or **Research Helper** (default, same as the main window), each answering exactly as the main window does, using the session's transcript, documents and screenshots (hover the arrow to see the current one). Your choice is remembered. Times in an answer are links that switch to Transcript; **View screenshot #ID** opens the screenshot viewer. **Stop** ends an answer you no longer need; a failed answer shows one line with **Retry**. Auto-answers and explanations appear in the Transcript view, not here. A badge on the Chat button counts new entries while you're in another view. The conversation is saved with the session, so reopening shows it, and it appears in the main window's chat log right after each answer. |
| Companion Transcript view: live transcript, Explain, auto-answers | Available (BU225, reworked 2026-12-07, owner check pending) | In the companion, the **Transcript** view shows the live transcript as bubbles (You / Others or Speaker N, HH:MM) and follows the newest line; scroll up to read back and **Jump to live** returns. Click or drag over lines to select them (Ctrl adds, Shift extends): a small bar offers **Explain** and **Copy**. Explain answers the selected question directly, or says simply what is being discussed and what it means, in 1–2 short sentences using about a minute of earlier talk. The card shows only the answer (the selection stays highlighted in the transcript). Questions heard in the meeting are detected every ~5 s and answered automatically once the question has finished: the answer waits for the next chunk (or a few seconds of silence), and if the speaker kept going, the complete question is answered instead of the first half. Answers and explanations appear in a panel at the bottom of the Transcript view, right above **Ask anything**, **one at a time**: **‹ ›** or the **Left/Right** arrow keys move between them, and a new one comes to the front. Auto-answers are labelled "Heard in meeting · 14:05"; bold and lists render, and "From transcripts: No answer found" lines are left out when another source answered; the question's lines get a gold marker and a **?** that brings its answer to the front. The **Auto-answer: on/off** switch in that panel starts or stops detection right away (same setting as Settings → AI & assistants → **Companion auto-answers**, default on; each detected question uses AI credits). If the AI service refuses detection (for example no credits left), the panel says so in one line with what to do. Without an AI key auto-answer stays off and a line says "Add an AI key in Settings → AI to get answers". Detection model and "only questions aimed at me" follow the Live Q&A settings. |
| Companion-first launch and recording | Available (BU224, owner check pending) | Chronicle opens the companion by default. Starting a session brings it forward and hides the main window. **Home** or the tray’s **Open Chronicle** brings the main window back while recording continues. The main window’s detach buttons open **Transcript** and **Chat** in the companion. **Stop** leaves the session’s notes and transcript accessible until you start another session or close the companion. Settings → General → **Companion window** has **When Chronicle opens** (Companion window / Main window) and **When a session starts** (Show only the companion / Keep the main window in front). |
| Companion Notes | Available (BU226, owner check pending) | Type in **Notes** while recording or after Stop. Chronicle timestamps each line and saves automatically. Click **Enhance** to polish your notes in one click (see Enhance my notes); **Undo enhance** brings your original back. During recording, the existing focus-notes shortcut opens Notes in the companion when it is open. Notes use the existing notepad settings. |
| Survives audio device changes mid-call (e.g. headset switch) | Available | |
| Pause / resume / stop; unfinished sessions repaired on next start | Available | |
| Upload audio (WAV, M4A/Voice Memos, MP3, FLAC, OGG, Opus/WhatsApp notes) as a session | Available | Sessions → Import… → Audio recording… |
| Upload a text transcript as a session | Available | Sessions → Import… → Text transcript… |
| Processing modes: Live / Light (transcribe after) / Live cloud | Available (BU180, owner check pending) | The start pop-up has a **Mode** row: **Live** (transcript and live answers on this computer), **Light** (records only, transcribes after the meeting, live answers off) and **Live (cloud)** (live transcript from the service set under Transcription engine). Settings → Recording → **Processing mode** sets the default and when Light sessions are transcribed: right after the meeting (default), when the laptop is plugged in, or when the computer is idle for N minutes (keyboard and mouse idle on Windows; low CPU load on macOS and Linux). A waiting session shows **Transcribe later** in Sessions, then **Transcribing… 40%**, and a desktop notification says when the transcript is ready. Waiting sessions survive closing the app. |
| Detect meetings automatically and offer to record (Windows and Linux; macOS in BU203) | Done (BU202, owner check pending) | Settings → Calendar → Meeting detection: on/off, start without asking, stop when the call ends, reset “Never for this app” |
| macOS and Linux recording | Planned (BU203, BU204) | Currently Windows-first |

## 2. Transcription

| Feature | Status | Notes / Settings |
|---|---|---|
| Live transcript on this computer (NVIDIA Parakeet v3, multilingual) | Available | Settings → Recording → Live transcription |
| Chat-style transcript bubbles: you (mic) vs others (computer audio), grouped with times | Available | Transcript filter: all / mic / system |
| Voice activity detection skips silence | Available | Settings → Recording |
| Speaker detection ("Speaker 1, 2…") on this computer | Available (QA in progress, BU170) | Session ••• menu → enable/disable |
| Name the speakers | Available (BU196) | Click a speaker label to rename that speaker across the session. Speaker names appear in text downloads, assistant evidence, and transcript search. Setup asks for an optional display name for the main microphone speaker. Settings → Recording changes that name and controls suggestions from earlier sessions. |
| Remember voices across sessions (off by default) | Available (BU197) | Settings → Privacy → Remember voices. When you name a speaker, Chronicle keeps that voice on this computer only (a small file in the data folder, never uploaded). After speaker detection in a later session, people it recognises show as "Name (suggested)"; click the label and press OK to confirm, or type another name to correct it. Match strictness: Normal or Strict. "Forget" removes one person and "Forget all voices" removes everything, each after a confirmation. Nothing is stored while the switch is off, and turning it off keeps what is already stored until you forget it. Voices are learned from sessions diarized while the switch is on. |
| Cloud transcription with your own key (Groq Whisper, OpenAI Whisper/GPT-4o, Deepgram Nova) | Engines implemented (BU178). Settings and live use planned (BU179–BU180) | Settings → Recording → Transcription engine |
| Remember voices across sessions (off by default) | Planned (BU197) | Settings → Privacy |
| Cloud transcription with your own key (Groq Whisper, OpenAI Whisper/GPT-4o, Deepgram Nova) | Available (BU179, Windows owner check pending) | Settings → Recording → Transcription engine |
| Transcription language and mixed Spanish/English sessions | Available (BU205, owner check pending) | Settings → Recording → **Transcription language** defaults to **Auto-detect**. Override it for one recording in the start pop-up. A fixed language is a hint for cloud transcription. Local Parakeet detects speech automatically. |
| Summary and answer language | Available (BU205, owner check pending) | Settings → General → **Write summaries and answers in**. Use the session language or select a language. |
| English and Spanish interface | Available (BU205, owner check pending) | Settings → General → **Interface language**, then restart Chronicle. The first Spanish catalog covers the settings navigation, language controls, Start Session pop-up and core session labels. |

Local Parakeet is the default and detects the spoken language automatically. With live transcription enabled, choose a cloud provider, model, and language in Settings → Recording → Transcription engine. The card shows an estimated cost per audio hour. Save the provider's API key in the system credential store and click Test to transcribe a short built-in English sample.

The recording bar shows a cloud icon naming the service that can receive live audio. Engine, model, and language changes apply the next time you start recording a session. On computers that report battery status, **Use cloud only when on battery** starts live transcription locally when plugged in and suspends uploads if you plug in during a cloud recording. The explicit Test button can send the built-in sample on external power. Chronicle fills gaps in the saved audio locally after recording.

## 3. Screenshots

| Feature | Status | Notes / Settings |
|---|---|---|
| Full-screen and region snips during a session | Available | Global hotkey (default Ctrl+Alt+S) while recording |
| Optional import of Win+Shift+S snips from the clipboard | Available (off by default) | |
| Each screenshot placed on the timeline with a description from what was said around it | Available | |
| AI description, visible text and keywords | Available | Viewer → Generate context |
| Screenshot viewer: zoom, filmstrip, edit description, search text across sessions | Available | F1 inside the viewer for help |
| Assistant answers link to the screenshot they used | Available | |
| Smaller screenshot files and cached filmstrip thumbnails | Available | New captures use WebP by default, with JPEG fallback where WebP is unavailable. Existing screenshots get cached thumbnails on first viewing. |
| Screenshot format, quality and conversion | Available (BU176) | Settings → Storage → Screenshots. Choose WebP, lossless PNG or JPEG. Quality applies to WebP and JPEG. Convert existing screenshots replaces PNGs in the background when the new file is smaller. |

## 4. Sessions and organisation

Open a session from Sessions to see its overview. **Resume session** continues
recording in the same session. **Sessions** at the right of the overview header
returns to the list. **Edit** saves a local
meeting description. **Open** on Summary, Notes, Transcript or Documents
shows a focused view in the main window. **Back to overview** restores the
overview and its unsent question. The overview question starts a new chat
scoped to the session. Select a previous conversation or use **View all**
to resume a saved chat. **Summary actions** contains templates, regeneration,
the previous version, reading controls, export and action items.

| Feature | Status | Notes / Settings |
|---|---|---|
| Sessions explorer with List/Cards and status (transcribed, summarised, speakers) | Available | |
| Session documents (.txt, .md, .pdf, .docx) attached to a session and used by the assistant | Available | Sessions → session menu → Documents |
| Detached transcript window (stay-on-top) | Removed (BU237) | Replaced by the companion window. "Detach transcripts window" in the main window opens the companion's Transcript view; main-window Notes now open in the dock workspace (BU243) |
| Folders (projects, clients, courses), tags, folder-wide questions | Available (BU190, owner check pending) | Sessions has the same folder sidebar in List and Cards (All sessions and named folders with colour swatches; All sessions also includes unfiled sessions). Click **+ New folder**, drag a session card onto a folder, or use the session menu → **Move to folder** / **Tags…**. Click a **#tag** chip (or **Tags** for several tags) to filter; **Clear tag** removes the filter. Right-click a folder to edit or delete it; deleting asks first and moves its sessions to Unfiled. The Start Session pop-up has a **Folder** picker that remembers the last folder. In the assistant, choose **Folder: …** in the scope list to ask about every session in that folder; answers never cite sessions outside it. Settings → Library: default folder for new sessions, show tags on cards, and **Manage folders…** (name, colour, icon, kind: project, course or other). |
| Live notepad with timestamped notes | Available (BU191) | Select a session and click **Notes** to write or edit Markdown. Notes save locally as you type. Hover over a paragraph for its time and nearby transcript. Settings → Library controls workspace layout, font size, timestamps, and the focus shortcut. |
| Notes render Markdown as you type; screenshots in notes | Available (owner check pending) | Typing `## ` makes a heading and the marks disappear; `- ` / `1. ` / `- [ ] ` make bullets, numbered items and checkboxes (click to tick), `> ` a quote, `---` then Enter a divider. `**bold**`, `*italic*`, `` `code` ``, `~~strike~~` and `[text](url)` (Ctrl+click opens) apply when you close them. Backspace at the start of a line makes it a plain paragraph again; Tab / Shift+Tab nest list items. Notes are still saved as Markdown. **Snap** (companion) / **Screenshot** (main notepad) lets you select part of the screen; the picture is centred in your notes and also saved with the session's screenshots. Pasting an image does the same. Double-click a picture to open it. On Linux Wayland (Hyprland, Sway, GNOME, KDE) screenshots use `grim` and `slurp`, which must be installed: the screen dims with an orange frame, drag to pick an area (Esc or the button, now reading **Cancel**, stops). **Ctrl +** / **Ctrl −** (or Ctrl =) make the notes text bigger or smaller, from 8 to 32 pt; the size is saved as Settings → Library → notes font size. |
| Pre-meeting briefs: last related sessions (same people, folder or similar title), open action items, unanswered questions and **Open last session**, in the New Session pop-up and the calendar reminder (owner check pending) | Available (BU201) | Settings → Calendar → **Pre-meeting briefs**: show briefs, minutes before the event, past sessions to include |
| Read the calendar to name and file sessions: during an event the New Session pop-up fills in its name and folder and shows who is invited; "Up next: … at 15:00" with **Start** names a session after the next event. Works offline from a local cache (owner check pending) | Available (BU200) | Settings → Calendar → **Prepare sessions from your calendar**: Read my calendar, auto-fill name and folder, Load my calendars (pick which to read), folder rules (`Calculus -> Calculus II`), **Suggest a folder in the event reminder** (BU266, on by default: the five-minute reminder shows "Folder: … (suggested)" picked from the event title, its repeating series, past sessions at the same weekday and hour and the same calendar, only when one folder clearly wins; **Prepare** files the session there and **Undo** puts it back) |

When recording, **Ctrl+Shift+N** focuses Notes from another app on Windows. If the system shortcut
is unavailable, it works while Chronicle has focus. Specific Session answers can cite saved text as
**User note** evidence.

## 5. AI assistant and summaries

| Feature | Status | Notes / Settings |
|---|---|---|
| Automatic summary when a session stops | Available | Settings → Summaries → Summarize after a session ends |
| Summary types: key points, action items, decisions, full | Available | |
| Assistant: ask about one session (Specific Session) or all of them (Any Session), with citations and times | Available | Scope selector in the assistant panel |
| Smart search: rare words, stems, stop words, follow-up questions, EN/ES accents | Available | |
| Live answers: detects questions during the call and suggests answers from the transcript and documents | Available (companion, BU225; BU237) | Settings → AI & assistants → **Companion auto-answers** (on/off) with **Only questions aimed at me** (answer only questions addressed to you); the model for spotting and answering is Settings → AI & assistants → 4. Model per job → **Live answers** ("Default" = the main model) |
| Speaker-aware answers ("what did Speaker 2 ask?") | Available | |
| Choose the AI service: OpenRouter, OpenAI, Anthropic, local (Ollama / LM Studio), custom URL; a model per feature | Available (BU185, BU186) | Settings → AI & assistants: 1) pick the service, 2) key or server address + "Test connection" (green tick or a plain error such as "Key rejected" / "Ollama is not running"), 3) the model (lists load from the service), 4) a model per job: Answer chat, Live answers (answers and question spotting) and Image context (screenshots and attached images), each "Default" (the main model; Image context keeps its built-in vision model) unless you pick one; only for services with a model list (OpenRouter, Ollama, LM Studio, Custom), an OpenAI or Anthropic key runs every job on the main model. Advanced: temperature, assistant instructions. "OFFLINE" badge when everything runs locally. Your OpenRouter key and model are kept on upgrade |
| Enhance my notes (one-click polish) | Available (BU236, owner check pending; replaces BU192's review flow) | Click **Enhance** in the companion Notes or **Enhance notes** in the main window's Notes. In one click the AI polishes your notes without changing what you meant: fixes grammar and spelling, fills clear gaps from the transcript, carries out instructions you wrote in the notes (e.g. *"Here say what she mentioned about the delivery"* becomes the answer, in the same concise tone), gives each picture a short title and caption, and tidies the Markdown (headings, bullets, bold). Your order, tone and language stay; picture files never change. The notes stay read-only while it works. **Undo enhance** restores your exact original notes, also after you close and reopen the session (it asks first if you edited since). With no notes it writes short notes from the transcript; with no transcript yet it fixes the writing only. No settings. Uses the AI service from Settings → AI & assistants. |
| Custom summary templates (BU193) | Available (owner check pending) | Settings → **Summaries** (BU233): **Default template** (starts on Chronicle default), **Folder defaults** (a folder's own template comes first), the **Templates** list (Create template, Edit, Duplicate, Delete — asks first, built-ins can't be deleted —, Import…, Export…; double-click edits) and **Summarize after a session ends**, and **Describe screenshots before the summary** (BU235): when a session ends, each screenshot and notes picture without AI context is described first ("Describing screenshots 3/12…") and the summary can mention what was on screen at its time; Only sections with **Screenshots** ticked use the descriptions; Regenerate uses stored descriptions and never describes new ones (BU238). Privacy: this sends the screenshots to your AI service, so it is on by default only for a local service (Ollama / LM Studio) and off for cloud services. If the model cannot read images the summary is still made from the transcript and one line says why. A template is a list of sections (title + short instruction); the built-in default is called **Chronicle default** (BU231). In **New template / Edit template** each row is one section: **+** adds a row, its ▾ arrow reuses one of Chronicle's sections (Overview, Key Points, Due Dates — which become calendar cards —, Decisions, Open Questions) or a section from another template; ↑ ↓ (Alt+↑/↓) reorder, ✕ removes. Limits: name and titles up to 4 words, instructions up to 50 words, up to 10 sections; Save stays off and one line says what to shorten. Built-ins open read-only with **Duplicate to edit** (BU232). Each section row has **Uses:** checkboxes — Transcripts, Documents, Notes, Screenshots — and only the ticked sources are sent for that section (new sections and Chronicle's start on Transcripts); the + ▾ menu lists section names (BU238). Try on a session sends its transcript to your configured AI service for a preview. In a session Summary, the **Template** dropdown shows the template that made it ("Made with: …"); pick another and click **Regenerate**: the summary stays readable while the new one is made and is replaced in place; if it fails, the old one stays and one line says what to do. **Previous version** swaps back to the summary before the last Regenerate (one level). Due Dates sections become calendar cards even when renamed (BU234). |
| Action items with owner, due date and transcript moment; tick, edit, delete (with confirmation) or add by hand; send an item to Google Calendar; open list across all sessions with folder, owner ("Assigned to me") and due-date filters. Also in exports and the MCP `get_action_items` tool | Summary window → Action items, Sessions → session menu → Action items…, Sessions → Folder tools… → Open action items (BU198) | Settings → Library → Action items (find after each summary, your name, default time for calendar events) |
| Study mode: study guide, flashcards, practice questions, Anki export | Planned (BU199) | Difficulty, count, language |
| Action items with owner, due date and transcript link; cross-session list | Planned (BU198) | Auto-extract, your name |
| Study mode: study guide, flashcards, practice questions, key terms, Anki export | Available (BU199) | In Sessions, choose **Study…** in a transcribed session's ••• menu, **Study…** when you right-click a folder, or **Folder tools… → Study folder…** (course folders are listed first). Tick the lectures to include and what to make (Study guide, Flashcards, Practice questions, Key terms), then **Generate**; it runs in the background. Every item shows the lecture and time it came from (click it to read that moment and open the session) and a **Slide** link to the screenshot on screen then. Practice answers stay hidden until **Show answer**. Flashcards: Flip, **Knew it** / **Didn't know** (progress is saved), and **Export to Anki (CSV)…** (Anki: File → Import). Material is kept in the `study` folder of your data folder and reopens next time. Settings → Library: Study difficulty, Study questions (how many), Study language, Study: lectures in a folder (all / latest 5 / latest 10). Uses the AI service from Settings → AI & assistants. |

## 6. Integrations and export

| Feature | Status | Notes / Settings |
|---|---|---|
| Google Calendar: send due dates and events | Available | Settings → Calendar (account, target calendar, OAuth client) |
| Session export to Markdown, PDF, Word, plain text or clipboard. Markdown ZIP export for session folders | Sessions → session menu → Export… or Sessions → Folder tools… → Export folder… (BU194) | Settings → Library → Export defaults (format, sections, filename pattern and save folder) |
| Send to Notion (summary, notes, action items; never transcripts/screenshots unless chosen) | Planned (BU195) | Settings → Integrations → Notion |
| AI coding tools: let Claude Code, Codex or a compatible MCP client read your sessions | Available (BU187, BU188, packaged Windows launch pending verification) | Settings → Integrations → AI coding tools. Off by default. Enable it, copy the client setup, and choose which data and tools to expose. Summaries, transcripts and screenshot descriptions are selected on a fresh setup. Attached documents are unavailable. Restart clients after changing access. |

The export dialog lets you include the summary, personal notes when available, action items from
saved summaries, the transcript with speaker labels or saved names, and screenshots. Markdown keeps
screenshots in a companion folder, so keep it beside the exported file. Folder ZIPs contain their own
screenshot assets. Plain text includes screenshot captions.

## 7. Storage, performance and privacy

| Feature | Status | Notes / Settings |
|---|---|---|
| One shared transcription model, unloaded after 5 min idle | Available | |
| Background processing (stop/close never freeze the window) | Available | |
| API keys in the system credential store (one per AI service) | Available | Settings → AI & assistants |
| Data folder separate from the install folder | Available | Chosen in the setup wizard |
| Storage page with disk usage | Available (BU171) | Settings → Storage: total disk used, split into audio, screenshots, documents, database and models; data folder path with an Open folder button. Measured in the background |
| Compress audio after each session (~10× smaller) | Available (BU172–BU173) | Settings → Storage → Audio files: a "Compress audio after each session" switch (on by default), a quality choice (Small 16 kbps, Balanced 24 kbps, High 32 kbps) and a "Compact now" button for older sessions. When a session finishes, its 5-second chunks are merged into one small file per source (mic, system) in the background; the status bar shows "Compacting audio…" then the space saved. The original audio is deleted only after the new file is checked. Batch transcription and speaker detection work on compacted audio. When stored audio is gone, the corresponding actions are disabled with “Audio was removed to save space” |
| Audio retention and per-session pin | Available (BU174) | Settings → Storage → Audio files → **Keep audio** offers Forever (default), 90 days, 30 days, 7 days, or Delete once transcribed. A shorter policy shows an estimate and asks for confirmation. Save Settings to apply it. Age is measured from the end of the session. Chronicle checks eligible sessions in the background at startup and after finalization. In Sessions, use **••• → Always keep this session's audio** to protect a recording. Cleaned sessions show a **text only** badge. Their transcripts, summaries, screenshots, and notes stay available. |
| Per-session storage breakdown and clean-up | Available (BU175, Windows owner check pending) | Settings → Storage → **Session storage**. Sort by any column and use **Columns** to choose what is visible. Save Settings to remember both choices. Select one or more sessions to open their folders, compress their WAV audio, or remove audio from fully transcribed, unpinned sessions. Cleanup asks for confirmation and shows progress. **Downloaded models** lists local model sizes and lets you remove idle models. |
| Hardware check and recommended setup | Planned (BU181) | Setup wizard; "Check my computer again" |
| Hardware check and recommended setup | Available (BU181, owner check pending) | First-run setup recommends Live or Light using your computer’s memory and CPU. Accept the recommendation or choose a mode. Settings → Storage → **Check my computer again** shows a fresh suggestion. **Processing mode** and **Transcription engine** under Recording let you change your defaults. |
| Lower priority during calls, thread count, idle unload, compact model when accurate | Available (BU182, owner check pending) | Settings → Storage → **Background work**: CPU threads for transcription (Auto or 1–N), Lower priority during meetings (on), unload the speech model after 1 / 5 / 15 minutes or never, Use compact model when accurate on this CPU (Auto), and an optional memory and CPU readout in the status bar (off). Speaker detection you request during a recording waits and starts after you stop. |
| Transcribe on the graphics card | Available (BU183, owner check pending) | Settings → Storage → **Background work** → **Use graphics card (faster)**: Auto (default) or Off. The line under it names the card and whether it is used. Needs the optional GPU install (`requirements-gpu.txt`); without it, or if the card fails to start, Chronicle uses the processor and says so once. About 5–7× faster on an RTX 5060. Speaker detection still runs on the processor. |
| GPU acceleration | Planned (BU183) | Auto / Off |
| Resource benchmark (developer tool) | Available (BU184) | Not in the app. Run `python -m tools.benchmark <session_folder> --mode live\|light\|cloud` to replay a stored session and print peak memory, CPU, time and disk use (also saved as JSON). Local modes need no network; cloud mode sends audio only with `--allow-cloud-upload` and a saved key. See docs/setup.md |

## 8. Appearance and app

| Feature | Status | Notes / Settings |
|---|---|---|
| Light, Dark and Follow system | Available (BU241; desktop check pending) | Settings → General → Colour mode; restart to apply. Legacy themes map without rewriting user data. |
| Reduce motion | Available (BU241) | Settings → General; immediate controls and progress, no temporary companion flashes. Also turns off BU278's popover and meeting-card fade/slide. |
| Apple-inspired clean look | Available (BU278; desktop check pending) | Light and Dark: Apple greys, even 4/8/16/24/48 px spacing, 12–14 px card corners, the system font (SF Pro, Segoe UI, Noto Sans/Inter on Linux), soft shadows only on floating surfaces, 150–250 ms ease-out motion. Chronicle's teal stays the accent. The retro pixel theme is unchanged. |
| Semantic companion styling | Available (BU241; desktop check pending) | Neutral reading, view-coloured toolbar, 110 px keyboard switch, F2 title rename and retained stopped content. |
| First-run setup wizard, model download and verification | Available | |
| Log file, crash dialog, single instance | Available | Settings → Maintenance → Log folder |
| Rebuild the search index | Available | Settings → Maintenance → Reindex all |
| Windows installer with a choosable install folder | Available | |
| macOS (.dmg) and Linux (AppImage) installers | Planned (BU204) | |

## 9. Chronicle Cloud (optional subscription)

Everything local stays free and fully customisable. Chronicle Cloud adds everything that needs a server.
No account is needed to use Chronicle.

| Feature | Status | Plan | Notes / Settings |
|---|---|---|---|
| Account and sign-in (email link, Google, GitHub) | Planned (BU206, BU207) | Free | Settings → Account. Signing out never deletes local data |
| Subscribe, change plan, cancel, student discount | Planned (BU208) | — | Hosted checkout and billing portal; card details never touch Chronicle |
| Plan and usage meters, gentle limits, fallback to own key/local engine | Planned (BU209) | Plus, Pro | Settings → Account |
| Chronicle AI: AI features with no API keys, curated models per feature | Planned (BU210, BU211) | Plus, Pro | Settings → AI & assistants. Prompts and answers are not stored |
| Chronicle Cloud transcription (live or after the meeting) | Planned (BU212) | Plus, Pro | Settings → Storage. Audio discarded after transcription |
| Sync and backup between computers and mobile | Planned (BU214) | Pro | Off by default; choose data types and folders; optional end-to-end encryption |
| Export, delete cloud data, delete account, data region | Planned (BU215) | Pro | Settings → Account → Data; `docs/privacy.md` |
| Share links (summary, notes, action items, optional transcript), expiry, password, revoke | Planned (BU216, BU217) | Pro | Session menu → Share… |
| Shared folders with Viewer / Editor roles | Planned (BU218) | Pro | Folder menu → Share folder… |

BU213 lays the groundwork for sync with no visible change.

Proposed plans (see `docs/project_brief.md`, Business Model): **Free** (local, own key) · **Plus** (Chronicle AI +
cloud transcription) · **Pro** (Plus + sync, storage, sharing, mobile app).

## 10. Mobile app (iOS and Android, with Chronicle Pro)

| Feature | Status | Notes / Settings |
|---|---|---|
| Browse synced sessions, offline cache | Planned (BU219) | Theme, default view |
| Record in-person meetings and classes, photos of whiteboard/slides on the timeline, upload and transcribe | Planned (BU220) | Wi-Fi only upload, quality, default folder |
| Assistant, notes, action items, study mode on the phone | Planned (BU221) | Model choice, flashcard length |
| Reminders before events with brief and open action items | Planned (BU222) | Lead time, daily digest |

---

## Settings map (target layout)

| Page | Contents |
|---|---|
| General | Colour mode (Light/Dark/Follow system; restart), Reduce motion (BU241), live transcription, auto-summary, logs, companion window keep on top (BU223), languages (BU205), default folder for new sessions, tags on cards, folder management (BU190) |
| Audio | Devices, speech threshold, noise filter |
| Storage & Performance | Disk usage, audio compression and retention, screenshots format, transcription engine, processing mode, background work, GPU (BU171–BU183) |
| AI | Service, keys/URL, model per feature, advanced instructions (BU186; replaces Model + API Key) |
| Summary | Default template, folder defaults, the template list (create, edit, duplicate, delete, JSON import and export), the auto-summary switch and Describe screenshots before the summary (BU193, BU233, BU235). Folder defaults take priority. |
| Calendar | Google account, target calendar, reading and folder rules (BU200), pre-meeting briefs (BU201) |
| Integrations | AI coding tools (MCP), Notion (BU188, BU195) |
| Account | Sign-in, plan, usage, sync, data controls (BU207–BU215) |
| Privacy | Remember voices (BU197) |
| Maintenance | Reindex, log folder |
| About | Version |


### Interface corrections (BU252)
- Drag Chat, Notes or Transcript to the top of the workspace for a single full-width
  view, with tabs to switch views. Drag left or right to split beside Chat; drag
  the divider to resize. The redundant Notes button below Scope is removed.
- Settings opens to fit the active screen and supports native moving, resizing
  and maximizing; preference draft Save/Discard behavior remains available.
- Start Session and session search use the active theme; shared buttons have
  consistent padding and selected-state styling.

### Companion corrections (2026-12-12)
- Composer + adds documents to the displayed session through the existing local Documents workflow, from Notes, Transcript or Chat. Start a session to enable it.
- Document extraction runs in the background; the companion remains usable.
- Auto-answer has readable checked/disabled colors in both themes.
- Each launch resets to the main window with a single Chat pane; session-start companion preference still applies when recording begins.

- Mic and system-audio toggles sit below the scope bar. Chat Scope and Search
  content support explicit folder selection (BU253).

Session Overview uses tinted source cards and compact expand buttons. Use Back
from a source to return to the same overview and unsent question. The sidebar's
Chat/Sessions switch shows the active workspace, with Sessions selected while
you read a session overview. In a narrow split view, the composer and Notes
actions stay within their panes and the home actions can stack.

### OpenRouter credit reservations (BU256)

OpenRouter calls default to a maximum of 4096 output tokens when a feature does not
set its own limit. Explicit feature budgets remain unchanged. This avoids reserving
credits for the model’s entire response window; actual input cost and key spending
limits can still cause credit errors.

### Chat message presentation (BU259, BU260)
User messages use compact rounded bubbles aligned to the right; short messages
fit their text and long questions wrap with the Chat pane. Assistant replies stay
plain on the canvas, with tighter spacing between turns. Hover over a user message
to see its local sent date and time, including reopened conversations. Existing
appearance settings control the theme; no new setting is needed.

In Light and Dark, Chat messages use larger editorial type for reading. When a
predefined answer style cites transcript evidence in the supported format, Chat
shows green timestamp tags and italic source quotations. New built-in answers retain this styling when the conversation is reopened
(BU264). Custom styles and older answers saved without presentation metadata
use ordinary Markdown. Companion timestamp tags can open
the corresponding moment in the transcript.

BU260 timestamp tags have rounded pill backgrounds with centered text and balanced padding.

### Shared desktop typography (BU261, BU278)
Light and Dark use one family for chat responses, navigation, controls, headings,
transcripts and notes: since BU278 it is the system font (SF Pro on macOS, Segoe UI on
Windows, Inter, Noto Sans or Cantarell on Linux) instead of the editorial serif. Bold text
uses the face's real semibold, or medium where the font has no semibold. Chat
retains its larger reading size; Notes keeps its existing text-size setting.
Choose the theme in Settings → General and restart to apply it.

- Workspace: the left panel hides idle recording status; chat omits the conversation heading. Active recording status and history titles remain visible.

### Session selector (BU262)
The Chat header chevron opens the Sessions view. Click or Tab into the search
field to see the five latest sessions, or type to filter names. Suggestions use
the current UI font, comfortable row spacing and secondary dates. Mouse and
keyboard selection preserve the chosen session scope; existing theme settings apply.

Agenda: expanded event rows use consistent text sizes; prepared events show a green “Prepared” mark on cards and in the list.


BU243 owner correction (2026-12-14): window arrangement is shared across conversations.
Single/split panes and divider sizes follow the latest choice rather than a saved
conversation layout. Escape still clears scope and opens Chat home; reopening a
session chat restores the shared arrangement, including an explicitly single Chat
pane. Draft and reading position remain per conversation. Owner check pending.

### Apple-inspired visual polish (BU278)
Same features and layout, calmer look in Light and Dark. Neutral Apple greys
(white / #F5F5F7 surfaces, #1D1D1F text; black / #1D1D1F in Dark) with Chronicle's teal
accent. Each surface has one teal pill primary action: Start in the companion,
"Start recording" on the meeting card and Start in the start-session popover. Secondary
actions are quiet text buttons. Settings switches are teal when on and grey when off.
Floating surfaces (meeting card, start popover, chat composer) have a soft shadow. The
meeting card slides up 8 px as it appears, and the popover fades in without the bounce.
Settings → General → Reduce motion turns both animations off. No new setting: this
replaces the previous clean look.
