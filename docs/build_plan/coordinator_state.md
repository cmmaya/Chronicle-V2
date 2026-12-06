# Coordinator state

Updated: 2026-12-06 03:00 EST (earlier entries had wrong clock times)

Usage policy (owner, 2026-12-06): prefer Claude subagents; use Codex agents only when Claude usage is low/near limit.
Claude 5h window: 88% at 03:00, resets 06:20 EST -> new BUs go to Codex until then.

## Running
| BU | Worker | Where | Schema |
|---|---|---|---|
| BU176 | Codex | chronicle-codex3 (~/.codex-agents/chronicle-BU176) | none |
| BU174 | Codex | chronicle-codex1 (~/.codex-agents/chronicle-BU174) | v11 |
| BU179 | Codex | chronicle-codex2 (~/.codex-agents/chronicle-BU179) | none |

## Integrating
(none)

## Done / merged
- BU171, BU177, BU185 (before this run)
- BU189 (29127a7, schema v7)
- BU196 (e813120 + 1800ddd, schema v8; rebased onto v7, migration tests adapted)
- BU187 (merge 28e523a)
- BU172 (merge 3465a2e)
- BU178 (8deff1a)
- BU193 (a92fa6f, schema v9)
- BU186 (merge 0a91970) + fix 81009b1: BU178 and BU186 both defined secrets.get/set_provider_key; BU178's renamed to *_transcription_key
- BU173 (fb2b43d; coordinator allowed small edits to session_manager guard + window tooltip)
- BU188 (6ef4dc2)
- BU191 (af8beca + 412408d, schema v10; BU194 test adapted to real session_notes)
- BU194 (b587397 + b424c07, tests adapted to real v7/v8 tables)

## Failures / blocked
(none)

## Known test baseline
Main folder: `pytest tests --continue-on-collection-errors --ignore=tests/test_summary.py` (test_summary calls exit(1) at import).
Expected failures only: test_assistant_service, test_openrouter_client, test_bu114/116/117/147/149/152; collection errors test_bu034, test_fetch_transcripts, test_process_session12, test_recorder, test_recorder_simple.

## Next (startable)
BU190, BU192, BU197, BU198 (schema v12). After BU179: BU180 (also needs BU173, done).
Next schema number: v12. After BU179 + BU173: BU180.

## Notes
- Hourly scheduled check-in task could not be created (permission denied by auto-mode classifier); coordination continues from the original chat only.
