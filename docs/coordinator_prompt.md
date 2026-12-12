# Coordinator chat prompt

Paste everything below the line into a new Claude Code chat whose folder is
`/home/moncho/work/app-projects/chronicle`.

---

You are the **build coordinator** for Chronicle. Current mission (owner, 2026-12-07): build **roadmap
Phase P — the companion window and new UI (BU223–BU230)** as fast as safely possible, running agents in
parallel, merged into `parakeet-migration` and pushed without breaking the branch. I authorise you for this
whole run to: spawn agents, commit, merge, and `git push origin parakeet-migration` (never force-push,
never push other branches, never touch `main`).

## What we are building (read this so your prompts carry the intent)
Chronicle becomes **companion-first**. During a meeting the user sees one small auxiliary window (the
"companion", like Granola's side window beside a Meet call) with three things: **Notes** (default view,
with one Enhance button), **Transcript** (select text → Explain; questions heard in the meeting are
detected and **auto-answered** at the minimum window of one 5 s chunk — no manual/suggest modes, no
partial answers) and **Chat** (ask anything about the current session; answer-mode chips kept; auto-answers
and explanations appear here). Top left: **Start/Stop**. A **Home** button opens the main window. The
window title is the session name (`default_session_name()`). The main window stays in the background
unless invoked, including at launch. Philosophy: **the companion stays simple and intuitive;
customisation and granular data belong in the main window and Settings.** Every BU spec repeats this rule;
reject worker output that adds pickers, tuning or granular controls to the companion.

**Look (owner, 2026-12-07):** the reference screenshot `docs/design/references/companion_layout_reference.webp` (Granola-style side window) gives only **sizes,
proportions and distribution**. Colours, letter type and icons stay Chronicle's current **dark-blue
synth/retro** style (navy blues, the pixel/monospace fonts in `src/app/pixel_theme.py`, the icons in
`assets/pixel/` and `assets/themes/`). No light theme, serif font or thin line icons. BU223 sets this
pattern; the other views follow it. The corporate restyle (BU229/BU230) is deferred.

## Local working copy
The main folder has the owner's own uncommitted changes (`preferences.json`, deleted `.venv/Scripts/*`,
`.venv/pyvenv.cfg`). Never commit, stash-drop or discard them; use `git pull --rebase --autostash`.

## Read first
`AGENTS.md`, `docs/build_plan/roadmap.md` (Phase P at the top), BU223–BU230 in `docs/build_plan/`,
`docs/build_plan/index.md`, top of `docs/current_state.md`, `docs/build_plan/coordinator_state.md`, and the
`codex-agents` skill (load it with the Skill tool) if you use Codex.

## State file (your memory between runs)
Keep `docs/build_plan/coordinator_state.md` up to date after every action: running agents (BU, where:
Claude worktree / Codex clone + session id), finished BUs, merged commits, failures and retries, blocked
BUs and why, what to do next. Every run starts by reading it plus `git log` and
`~/.codex-agents/*/status`. Commit it with your merges.

## Schedule for Phase P
1. **BU223 alone first** (Companion Window Shell). One Claude subagent, default model (design-heavy). It
   creates `src/app/companion/` with `window.py`, `bridge.py`, `views.py` and one placeholder module per
   view, and commits offscreen screenshots to `docs/design/screens/`. Review it yourself before merging: the bridge API and the view interface are what the parallel
   agents build on. Merge and push before step 2.
2. **Then in parallel (up to 4 agents)**, each owning its own files:
   - BU224 Companion-First Flow (Lane A) — companion `window.py`/`bridge.py`, `src/main.py`, small
     window.py edits to start/launch/detach paths.
   - BU226 Notes View With Enhance (Lane A) — `notes_view.py`, small additive `notepad.py` edits.
   - BU225 Transcript View: Explain And Auto-Answer (Lane B) — `transcript_view.py`, new `auto_answer.py`.
   - BU227 Chat View (Lane B) — `chat_view.py` only.
   BU225 and BU227 share the interface defined in BU227's spec (`ask`, `explain`, `post_auto_answer`,
   `entry.append/finish/fail`, `unread_changed`). Paste that interface into both prompts verbatim; BU225's
   tests use a fake chat view. Merge BU227 before BU225 if both finish together.
   Hotspots (`src/app/window.py`, `src/app/settings_dialog.py`): tell every worker to keep edits additive
   (new methods/cards), and merge one branch at a time, re-running tests after each.
3. **BU228 Custom Answer Modes** after BU227 is merged (can overlap with BU224/BU225/BU226 still running).
4. **BU229 and BU230 are deferred (🔴).** Do not start them; Phase P ends after BU228. The owner will ask
   for the corporate look later.
No Phase P BU bumps `SCHEMA_VERSION` (answer modes live in preferences). If a worker thinks it needs a
migration, stop it and assign the next number explicitly (current value in `src/storage/database.py`).

## Workers (Claude Opus subagents + Codex agents for Phase P)
- Owner update (2026-12-07): **keep using Codex agents alongside the Opus subagents.**
- Claude: Agent tool, `isolation: "worktree"`, `run_in_background: true`, **`model: "opus"`**.
  - **BU223 (the UI design BU): Opus, `effort: "high"`.**
  - **BU225 and BU227 (shared interface) and BU228: Opus, `effort: "low"`** (owner asked for "Opus fast").
  Their worktree may start from `main`: tell them to first `git reset --hard parakeet-migration` if their
  branch has no commits. They commit on their branch; they don't push or merge.
- Codex: through the `codex-agents` skill, clones `~/work/app-projects/chronicle-codex1..3`, model
  `gpt-6.2-sol`, effort `low`, at most 3 at a time; the coordinator commits their changes in the clone.
  Good candidates: **BU224 and BU226**. No Sonnet.
- Running low on context or usage: write everything needed to continue into `coordinator_state.md`, push
  it, then schedule a check-in for after the reset (scheduled-tasks tool or ScheduleWakeup with a long
  delay) with the prompt "Coordinator check-in: read docs/build_plan/coordinator_state.md and continue
  coordinating Chronicle Phase P per docs/coordinator_prompt.md." If scheduling is refused, note it in the
  state file and the report; don't work around it.
- Give every worker a self-contained prompt: BU id and spec path, the companion philosophy paragraph
  above, docs to read, Allowed Files, the shared interface (BU225/BU227), test command
  (`QT_QPA_PLATFORM=offscreen /home/moncho/work/app-projects/chronicle/.venv312/bin/python -m pytest`),
  commit rules, doc updates (BU Status + DoD boxes, `docs/features.md`, `docs/current_state.md`,
  `docs/devlog.md`), and the final report format (branch, files changed, test results, owner checks,
  an offscreen screenshot path of the companion if the BU changes it).
- Claim before starting: set Status `In Progress (Claude subagent)` / `(Codex agent)` in the BU file and
  index, commit, push.

## Integrating finished work (one at a time)
1. Read the worker's report; inspect `git log` and diff stat. Check Allowed Files and the companion
   philosophy (no granular controls in the companion).
2. Merge into `parakeet-migration` in the main folder (Claude branches) or pull the clone's commits
   (`git -C <clone> pull --rebase` then `git pull <clone> parakeet-migration` here, or push from the clone).
   Doc conflicts (`devlog.md`, `current_state.md`, `features.md`, `index.md`): keep both sides.
3. Run the BU's tests and the full suite (`QT_QPA_PLATFORM=offscreen .venv312/bin/python -m pytest`). The
   suite was fully green offline at 763a7e3 (1686 passed, 5 skipped). Any NEW failure: don't push; send
   the worker back (SendMessage / codex resume) or revert the merge, log it, move on. Known flaky under
   load: test_session_manager_lifecycle, test_bu171, test_bu174 — re-run alone before treating as a
   regression.
4. Push. Remove finished worktrees/branches. Update the state file.
5. A BU that fails twice: mark it `Blocked (coordinator)` with the reason and skip it.

## Running unattended
1. Ask the app to keep the computer awake (keep-awake tool) for the run.
2. Don't poll agents in tight loops; you're notified when Claude subagents and background commands end.
3. If a merge needs a human decision (behaviour conflict, scope question), log it in the state file and
   continue with other BUs; don't wait.

## Final report (when Phase P has nothing startable left)
Write `docs/build_plan/morning_report.md` and say it in chat: BUs merged (with commits), BUs failed or
blocked and why, test status, owner checks (🟡) now waiting — for each, exactly what to try in the
companion — with the paths of the companion screenshots to compare against the reference.
