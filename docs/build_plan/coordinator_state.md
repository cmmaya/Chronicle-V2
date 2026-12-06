# Coordinator state

Updated: 2026-12-06 02:45 (EST)

Usage policy (owner, 2026-12-06): prefer Claude subagents; use Codex agents only when Claude usage is low/near limit.

## Running
| BU | Worker | Where | Schema |
|---|---|---|---|
| BU194 | Codex | chronicle-codex2 (log ~/.codex-agents/chronicle-BU194) | none |
| BU196 | Codex (resumed with indexer/setup_wizard permission) | chronicle-codex3, session 01a24a40-0514-78f3-a4b8-d6801aa1f33e | v8 |
| BU172 | Claude subagent (sonnet) | worktree | none |
| BU186 | Claude subagent | worktree | none |
| BU187 | Claude subagent (sonnet) | worktree | none |

## Integrating
- BU189 (codex1): reviewed, test_bu164 made version-agnostic, full suite running. Schema v7.

## Done / merged
BU171, BU177, BU185.

## Failures / blocked
(none)

## Next
Startable after current: BU176, BU178, BU191, BU198 (needs schema? check), BU193/BU190 after BU189, BU173 after BU172, BU188 after BU186+BU187.
