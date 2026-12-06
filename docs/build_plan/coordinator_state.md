# Coordinator state

Updated: 2026-12-06 03:00 EST (earlier entries had wrong clock times)

Usage policy (owner, 2026-12-06): use both Claude subagents and Codex agents in parallel where possible; watch Claude usage.
Claude 5h window: 88% at 03:00, resets 06:20 EST -> new BUs go to Codex until then.

## Running (restarted 12:20 EST, both limits reset)
| BU | Worker | Where | Schema |
|---|---|---|---|
| BU174 | Codex (resumed session 01a24a5e-f1d0-7da0-ab76-cea8292140fe) | chronicle-codex1 | v11 |
| BU179 | Codex (relaunched) | chronicle-codex2 | none |
| BU190 | Claude subagent (default model) | worktree | none |
| BU192 | Claude subagent (default model) | worktree | none |
| BU197 | Claude subagent (sonnet) | worktree | none (voice profiles stored outside DB) |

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
- BU176 (6ac8323)
- BU194 (b587397 + b424c07, tests adapted to real v7/v8 tables)

## Failures / blocked
(none currently; see devlog of this file's history for the 03:02 Codex limit pause)

## Known test baseline
Main folder: `pytest tests --continue-on-collection-errors --ignore=tests/test_summary.py` (test_summary calls exit(1) at import).
Expected failures only: test_assistant_service, test_openrouter_client, test_bu114/116/117/147/149/152; collection errors test_bu034, test_fetch_transcripts, test_process_session12, test_recorder, test_recorder_simple.

## Next (startable)
Schema queue: BU174 v11 (running) -> BU198 v12 -> BU205 v13 (needs a language column on transcript rows; coordinator allows additive edits to the per-session picker, assistant prompt and Qt translation files; first attempt stopped with no changes). Run schema BUs one at a time. After BU179: BU180. After BU174: BU175. After BU190: BU199.
Next schema number: v12. After BU179 + BU173: BU180.

## Notes
- Hourly scheduled check-in task could not be created (permission denied by auto-mode classifier); coordination continues from the original chat only.
- Flaky: tests/test_session_manager_lifecycle.py (BU172 compaction) failed once under full-suite load while other agents ran; passes alone. Re-run before treating as a regression.
