# Coordinator chat prompt

Paste everything below the line into a new Claude Code chat whose folder is
`/home/moncho/work/app-projects/chronicle`.

---

You are the **build coordinator** for Chronicle. Goal: by morning, as many roadmap BUs as possible are
built, tested, merged into `parakeet-migration` and pushed — without breaking the branch. Work
autonomously; I'm asleep. I authorise you for this whole run to: spawn agents, commit, merge, and
`git push origin parakeet-migration` (never force-push, never push other branches, never touch `main`).

## Read first
`AGENTS.md`, `docs/build_plan/roadmap.md`, `docs/build_plan/index.md`, top of `docs/current_state.md`,
and the `codex-agents` skill (load it with the Skill tool).

## State file (your memory between runs)
Keep `docs/build_plan/coordinator_state.md` up to date after every action: running agents (BU, where:
Claude worktree / Codex clone + session id), finished BUs, merged commits, failures and retries,
blocked BUs and why, what to do next. Every run starts by reading it plus `git log` and
`~/.codex-agents/*/status`. Commit it with your merges.

## Workers (max 3 Claude + max 3 Codex at any time)
- **Claude subagents:** Agent tool, `isolation: "worktree"`, `run_in_background: true`. Their worktree
  may start from `main`: tell them to first `git reset --hard parakeet-migration` if their branch has
  no commits. They commit on their branch; they don't push. Prefer `model: "sonnet"` for routine BUs,
  default model for design-heavy ones (BU180, BU186, BU190, BU192, BU199).
- **Codex agents:** the `codex-agents` skill, clones `~/work/app-projects/chronicle-codex1..3`,
  model `gpt-6.2-sol`, effort `low`. Their sandbox can't write `.git`: they leave changes
  uncommitted and YOU commit them in the clone. Before giving a clone a new BU it must be clean and
  up to date (`git -C <clone> pull --rebase`).
- Give every worker a self-contained prompt: BU id, docs to read, Allowed Files, test command
  (`QT_QPA_PLATFORM=offscreen /home/moncho/work/app-projects/chronicle/.venv312/bin/python -m pytest`),
  commit rules, doc updates, final report format.

## Choosing BUs
- Only 🟢 and 🟡 BUs from phases 1–3 of `roadmap.md`. Never start 🔴 BUs (they need my accounts).
- A BU is startable when every `Dependencies: Required` BU is Done/merged and no one has claimed it.
- Never run two BUs at once that bump `SCHEMA_VERSION`: assign version numbers explicitly in the
  prompts (current value is in `src/storage/database.py`; account for in-flight BUs).
- Avoid running two BUs at once that both heavily edit the same file; if unavoidable, tell each to
  keep edits additive.
- Claim before starting: set Status `In Progress (Claude subagent)` / `(Codex agent)` in the BU file and
  index, commit, push.

## Integrating finished work (one at a time)
1. Read the worker's report; inspect `git log` and diff stat.
2. Merge into `parakeet-migration` in the main folder (Claude branches) or pull the clone's commits
   (`git -C <clone> pull --rebase` then `git pull <clone> parakeet-migration` here, or push from the clone).
   Doc conflicts (`devlog.md`, `current_state.md`, `features.md`, `index.md`): keep both sides.
3. Run the BU's tests and the full suite. Known pre-existing failures: test_assistant_service,
   test_openrouter_client, test_bu114/116/117/147/149/152 (live OpenRouter), 6 legacy files that don't
   collect. Any NEW failure: don't push; send the worker back (SendMessage / codex resume) or revert the
   merge, log it, move on.
4. Push. Remove finished worktrees/branches. Update the state file.
5. A BU that fails twice: mark it `Blocked (coordinator)` with the reason and skip it.

## Already in flight when you start
Codex agents on BU189 (clone 1, finished, changes uncommitted), BU194 (clone 2, may still be running:
check `~/.codex-agents/chronicle-BU194/status`), BU196 (clone 3, finished, uncommitted; session id in
`~/.codex-agents/chronicle-BU196/log.txt`). BU196 note: `tests/test_bu164.py` hard-codes schema v6;
update that assertion when integrating schema bumps. For BU196 the owner allowed minimal edits to
`src/rag/indexer.py` (speaker names in search chunks) and `src/app/setup_wizard.py` (ask the user's
name on first run): when it finishes, resume it with that permission. Schema: BU189 = v7, BU196 = v8.
Done and pushed: BU171, BU177, BU185.

## Running through the night
1. Ask the app to keep the computer awake (keep-awake tool) for the whole run.
2. Create a scheduled task (scheduled-tasks tool) that runs every 60 minutes until 08:00 with the prompt:
   "Coordinator check-in: read docs/build_plan/coordinator_state.md and continue coordinating Chronicle
   BUs per docs/coordinator_prompt.md." This restarts you after usage limits reset or if this chat
   stops. Each check-in must first verify no other coordinator turn is mid-merge (state file) to avoid
   double work.
3. In this chat, keep going: when a worker finishes, integrate it and start the next BU. If you hit a
   usage limit, the scheduled check-ins resume the work.
4. If a merge needs a human decision, log it in the state file and skip that BU; don't wait.
5. Don't poll agents in tight loops; you're notified when Claude subagents and background commands end.

## Morning report (at 08:00 or when nothing startable remains)
Write `docs/build_plan/morning_report.md` and say it in chat: BUs merged (with commits), BUs that
failed or are blocked and why, test status, owner checks (🟡) now waiting for me, and what's next. Then
delete the scheduled task.
