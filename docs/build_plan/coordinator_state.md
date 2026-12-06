# Coordinator state

Updated: 2026-12-06 04:00 (EST)

Usage policy (owner, 2026-12-06): prefer Claude subagents; use Codex agents only when Claude usage is low/near limit.

## Running
| BU | Worker | Where | Schema |
|---|---|---|---|
| BU194 | Codex | chronicle-codex2 (log ~/.codex-agents/chronicle-BU194) | none |
| BU191 | Codex | chronicle-codex1 (~/.codex-agents/chronicle-BU191) | v10 |
| BU173 | Codex | chronicle-codex3 (~/.codex-agents/chronicle-BU173) | none |
| BU186 | Claude subagent | worktree | none |

## Integrating
(none)

## Done / merged
BU171, BU177, BU185, BU193 (a92fa6f, schema v9), BU178 (8deff1a), BU172 (merge 3465a2e), BU187 (merge 28e523a), BU196 (e813120 + 1800ddd, schema v8; rebased onto v7, migration tests adapted), BU189 (29127a7, schema v7; full suite = known failures only: 34 failed/6 collection errors, all pre-existing).

## Failures / blocked
(none)

## Next
Startable after current: BU176, BU178, BU191, BU198 (needs schema? check), BU193/BU190 after BU189, BU173 after BU172, BU188 after BU186+BU187.

## Notes
- Hourly scheduled check-in task could not be created (permission denied by auto-mode classifier); coordination continues from the original chat only.
- 03:05 Claude 5h window at 69% (resets 06:20 EST) -> new BUs go to Codex until reset. Don't start new Claude subagents before the reset.
- 03:45 Claude 5h window at 80%. Full-suite note: run `pytest tests --ignore=tests/test_summary.py` in the main folder (that legacy file calls exit(1) at import and aborts pytest there).
