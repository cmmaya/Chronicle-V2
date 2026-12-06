# Coordinator state

Updated: 2026-12-06 03:00 EST (earlier entries had wrong clock times)

Usage policy (owner, 2026-12-06): use both Claude subagents and Codex agents in parallel where possible; watch Claude usage.
Claude 5h window: 88% at 03:00, resets 06:20 EST -> new BUs go to Codex until then.

## Running
- PAUSED (Codex usage limit until 17:19 local; auto-resume queued for 17:25): BU213 Sync data model (schema v14) — work uncommitted in chronicle-codex1, 3 migration tests (bu193 x2, bu196) still failing; session 01a24ccd-bef9-72e2-89ff-cb61ba5c0142 —, log ~/.codex-agents/chronicle-BU213 (BU207 dependency waived: no account fields used)
- PAUSED (same): Maintenance, session 01a24cd0-d373-78c0-a265-bf567c7e2474: make suite pass offline (34 'known' failures: live HTTP in unit tests, stale expectations, cp1252 fallback) — Codex, chronicle-codex2, log ~/.codex-agents/chronicle-greensuite

Done this round: legacy test collection errors fixed (merge f04fc9b): 1646 passed, 34 failed (known), 0 collection errors.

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
- BU197 (merge f67ee73)
- BU192 (merge 84b936b)
- BU179 (cdb032e; GPL alsa-derived test sample NOT bundled — owner decision, see morning report)
- BU174 (d54e078, schema v11)
- BU190 (merge, see git log; touched src/assistant/service.py for folder scope)
- BU198 (merge 781f3d6, schema v12)
- BU180 (merge 81638b6; processing mode stored in sessions/<id>/processing.json)
- BU175 (57ac242)
- BU199 (merge, study data in <data>/study/*.json)
- BU181 (hardware check; see git log)
- BU182 (08474c6; int8 check inert until assets/samples/parakeet_check.wav is supplied)
- BU205 (schema v13; Spanish catalog assets/translations/chronicle_es.ts needs owner review)
- BU184 (merge 167ace7)
- BU194 (b587397 + b424c07, tests adapted to real v7/v8 tables)

## Failures / blocked
(none currently; see devlog of this file's history for the 03:02 Codex limit pause)

## Known test baseline
Main folder: `pytest tests --continue-on-collection-errors --ignore=tests/test_summary.py` (test_summary calls exit(1) at import).
Expected failures only: test_assistant_service, test_openrouter_client, test_bu114/116/117/147/149/152; collection errors test_bu034, test_fetch_transcripts, test_process_session12, test_recorder, test_recorder_simple.

## Next (startable)
Schema is at v13; no schema BU in flight. (needs a language column on transcript rows; coordinator allows additive edits to the per-session picker, assistant prompt and Qt translation files; first attempt stopped with no changes). Run schema BUs one at a time. After BU179: BU180. After BU174: BU175. After BU190: BU199.
Next schema number: v12. After BU179 + BU173: BU180.

## Notes
- Hourly scheduled check-in task could not be created (permission denied by auto-mode classifier); coordination continues from the original chat only.
- Flaky: tests/test_session_manager_lifecycle.py (BU172 compaction) failed once under full-suite load while other agents ran; passes alone. Re-run before treating as a regression.
- Flaky under load: tests/test_bu171.py, tests/test_bu174.py (fail once in full suite while agents run, pass alone).
