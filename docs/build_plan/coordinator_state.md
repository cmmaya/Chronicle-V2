# Coordinator state

Updated: 2026-12-06 03:00 EST (earlier entries had wrong clock times)

Usage policy (owner, 2026-12-06): prefer Claude subagents; use Codex agents only when Claude usage is low/near limit.
Claude 5h window: 88% at 03:00, resets 06:20 EST -> new BUs go to Codex until then.

## Running
| BU | Worker | Where | Schema |
|---|---|---|---|
| BU176 | Codex — STOPPED by usage limit, nearly done, uncommitted (8 tests pass, status not set); resume session 01a24a5b-2918-72a3-8307-ac8b599fa796 | chronicle-codex3 | none |
| BU174 | Codex — STOPPED by usage limit, partial uncommitted (database.py, retention.py); resume session 01a24a5e-f1d0-7da0-ab76-cea8292140fe | chronicle-codex1 | v11 |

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
- 03:02 Codex hit its usage limit ("try again at 6:15 AM"). BU179 failed at start with no changes; claim reverted to Pending, clone2 clean. BU174 (clone1) and BU176 (clone3) were still running but their logs may show the limit: on resume, check ~/.codex-agents/chronicle-BU17{4,6}/ and either resume the session (codex exec resume <id>) or commit partial work only if tests pass.
- BU179 agent tried to download espeak-ng packages for test audio (no network, failed). Tell the next BU179 agent: no downloads; use synthetic/mocked audio.

## Known test baseline
Main folder: `pytest tests --continue-on-collection-errors --ignore=tests/test_summary.py` (test_summary calls exit(1) at import).
Expected failures only: test_assistant_service, test_openrouter_client, test_bu114/116/117/147/149/152; collection errors test_bu034, test_fetch_transcripts, test_process_session12, test_recorder, test_recorder_simple.

## Resume plan (after 06:20)
1. Check Claude usage; Claude window resets 06:20, Codex 06:15.
2. Handle BU174/BU176 (see above).
3. Restart BU179 (prompt in scratchpad is gone after reboot; rebuild from the template in docs/coordinator_prompt.md).

## Next (startable)
BU190, BU192, BU197, BU198 (schema v12). After BU179: BU180 (also needs BU173, done).
Next schema number: v12. After BU179 + BU173: BU180.

## Notes
- Hourly scheduled check-in task could not be created (permission denied by auto-mode classifier); coordination continues from the original chat only.
