# Chronicle — Agent Instructions

Local-first desktop app (PySide6) for recording, transcribing and querying meetings and lectures.
Audience: developers and students. Product and architecture rules: `docs/project_brief.md`.

## Where things are
- `docs/project_brief.md` — purpose, audience, principles, stack, constraints (stable).
- `docs/current_state.md` — short working memory: BUs in flight, known issues, gotchas, test baseline
  (history in `docs/archive_current_state.md`).
- `docs/code_map.md` — feature → module → main class/function → tests. Start here to find code.
- `.agents/skills/verify-bu/SKILL.md` — verification and pre-review checks for an existing BU.
- `docs/features.md` — user-facing feature list and where each setting lives.
- `docs/build_plan/index.md` — every Builder Unit (BU) with status; `docs/build_plan/BUxxx.md` — one BU spec.
- `docs/devlog.md` — append-only implementation log (`docs/archive_devlog.md` for older entries).
- `docs/setup.md` — development environment. `docs/architecture.md` — module overview (Spanish).
- `.opencode/` — agent roles (manager, builder, reviewer, debugger) and prompts for the BU pipeline.
- `src/` — desktop app code; `tests/` — pytest (`tests/test_buXXX.py` per BU).
- `server/` — Chronicle Cloud backend (Track C). `mobile/` — mobile app (Track D). **Both are archived for the
  next phase** (BU specs in `docs/build_plan/next_phase/`); do not start them. Focus is the desktop app.
  Both are optional: the desktop app must keep working fully offline and without an account.

## Working rules
- Work happens in Builder Units. Implement one BU at a time, within its Allowed Files.
- Product rules: friendly defaults, every user-facing choice in Settings with a one-line
  explanation, cloud use opt-in and visible, never block the UI thread, never delete user data
  without a setting or confirmation.
- After a BU: update `docs/current_state.md`, `docs/features.md` (if users see a change), the BU's
  Status, and append to `docs/devlog.md`. Update `docs/code_map.md` if you added or moved a module.
  Keep `current_state.md` under 2 pages: replace stale lines, don't append history (that goes in the devlog).
- Run tests with `python -m pytest`. Some OpenRouter-auth tests fail without a key; that is known.
- Do not commit `.env`, local `preferences.json` changes, `chronicle.db*`, `sessions/` or `.venv*`.

## Working outside a BU
- Small fixes may skip the BU pipeline: start from `docs/code_map.md` to find the code.
- Still run `python -m pytest` and compare with the baseline in `docs/current_state.md`.
- Append one line to `docs/devlog.md` saying what changed and why.

## Starting a BU ("start the BU", "start the next BU", "start BU185", "start lane B")
The owner usually just says "start the BU". Do this without asking:

1. **Sync first.** `git status` must be clean (commit or stash your own leftovers; never discard
   someone else's work). Then `git pull --rebase`.
2. **Pick the BU** from `docs/build_plan/roadmap.md`:
   - If the owner named a BU or a lane, use it.
   - Otherwise take the lane that has no BU marked `In Progress` by another agent (Lane A if both
     are free), and choose the first BU in that lane, going through the phases in order, that is still
     `Pending` and whose `Dependencies: Required` are all Done. A lane may move into the next phase
     before the other lane finishes, except into Phase 4+ (owner checks and 🔴 BUs).
   - Never start a 🔴 BU unless the owner confirms the listed setup is ready. If the next BU in the
     lane is 🔴 or waiting on the other lane, say so and offer the next startable BU instead.
3. **Claim it before coding.** Set `Status: In Progress (Lane X)` in the BU file and its row in
   `docs/build_plan/index.md`, commit `BUxxx: claim (Lane X)`, and `git push`. If the push is
   rejected, `git pull --rebase`; if the other agent claimed the same BU, drop yours and pick again.
4. **Build** within the BU's Allowed Files, following its Tasks, User Experience and
   Personalization sections.
5. **Commit small and often.** Before every commit: `git pull --rebase`, run the BU's tests, then
   commit `BUxxx: <what changed>` and `git push`.
6. **Finish:** run `python -m pytest` (note pre-existing failures, don't hide them), update the BU's
   Status (`Done`, or `Done (owner check pending)` for 🟡 BUs) and Definition of Done boxes, the index
   row, `docs/features.md`, `docs/current_state.md`, append to `docs/devlog.md`, then pull, commit,
   push. Report to the owner in plain words what was built and, for 🟡 BUs, exactly what they should check.

## Working with two AIs
- **Each AI uses its own clone** of the repository on the same branch (a second folder, e.g.
  `git clone https://github.com/cmmaya/Chronicle-V2.git chronicle-laneB && git checkout parakeet-migration`).
  Two agents must never edit the same working folder. Git worktrees cannot share a branch, so use clones.
- **Lane A** = storage, audio, transcription, performance, platform. **Lane B** = AI, assistant,
  organisation, export, integrations. Stay in your lane's files where possible.
- **Hotspot rule** for files both lanes touch (listed at the end of `roadmap.md`, e.g.
  `src/app/settings_dialog.py`, `src/app/window.py`, `src/storage/database.py`, the docs):
  `git pull --rebase` immediately before editing, make the smallest edit (new method/card rather than
  reshaping existing code), then commit and push immediately. New Settings card → new file in
  `src/app/settings/`; new `MainWindow` feature → the matching mixin in `src/app/main_window/`.
- **Schema migrations:** bump `SCHEMA_VERSION` and add the migration in a commit of its own, pushed
  right away, so the other lane builds on top of it instead of colliding.
- **Rebase conflicts:** keep both sides. For docs (`devlog.md`, `current_state.md`, `features.md`,
  `index.md`) merge both agents' entries; never delete the other agent's text. For code, re-run tests
  after resolving. If a conflict is about behaviour, stop and ask the owner.
- **Owner checks (🟡)** don't block the next BU; they are collected in roadmap Phase 4.

## Running more than two agents (subagents, Codex)
- When the owner assigns a specific BU (e.g. "Start BU189"), do that BU; skip lane selection.
- **Python:** reuse the main environment instead of building one per copy:
  `/home/moncho/work/app-projects/chronicle/.venv312/bin/python -m pytest tests/...` run from your
  own folder tests your copy of `src/`. Only create a new venv (`uv venv --python 3.12 .venv312 &&
  uv pip install -r requirements-dev.txt`) if your BU adds a dependency.
- **Claude Code subagents** work in a git worktree on their own branch: commit there, **do not push
  and do not merge**. The coordinating session merges each branch into `parakeet-migration`, resolves
  conflicts, runs the tests and pushes. Report: branch name, files changed, test results, owner checks.
- **Codex / other independent agents** work in their own clone and follow "Starting a BU" above
  (claim, pull --rebase, small commits, push).
- Database schema: only one in-flight BU at a time may bump `SCHEMA_VERSION`. If you need a migration
  and another agent's migration landed first, rebase and take the next number.
