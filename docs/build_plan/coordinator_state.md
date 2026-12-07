# Coordinator state

Updated: 2026-12-07 (Phase P run started)

Usage policy (owner, 2026-12-06): use both Claude subagents and Codex agents in parallel where possible; watch Claude usage.
Claude 5h window: 88% at 03:00, resets 06:20 EST -> new BUs go to Codex until then.

## Running
- BU228 Custom Answer Modes — Claude subagent (Opus low), worktree

## Next (PRIORITY, owner 2026-12-07)
Phase P — companion window and new UI, BU223–BU230 (roadmap top, docs/coordinator_prompt.md "Schedule for Phase P").
BU223 first, alone (Opus high). Then in parallel: BU224 + BU226 on Codex (clones codex1/codex2, gpt-6.2-sol low),
BU225 + BU227 on Opus low; BU228 (Opus low) after BU227. BU229/BU230 deferred (owner). Owner update 2026-12-07: keep using Codex too;
if context/usage runs low, save state here, push, schedule a check-in (see coordinator_prompt.md Workers). Companion look: reference sizes/distribution, Chronicle dark-blue retro fonts/icons. No schema bump.

Done this round:
- Legacy test collection errors fixed (f04fc9b).
- Suite passes offline (059128d): injected AI client honoured in src/assistant/service.py (test-only path; app never injects), stale test expectations updated.
- BU213 sync data model merged (c10cbb2), schema v14; BU207 dependency waived (no account data). unixepoch() replaced by strftime('%s','now') for older SQLite. Migration verified on a copy of the real chronicle.db.
- Flaky bu174/bu182 tests made deterministic (test-only).
- Suite now: 1686 passed, 5 skipped, 0 failed, offline.

## Integrating
(none)

## Done / merged
- BU226 Notes View With Enhance (Codex, merged; window.py conflict with BU224 in _open_companion resolved keeping both), suite 1737 passed.
- BU224 Companion-First Flow (Codex, clone commit 2294dc6, merged), suite 1732 passed.
- BU225 Transcript View (merge 0b0af71), suite 1720 passed. Glue (chat.set_ai_hint, chat.scroll_to_entry, auto_answer mode from answer_modes) delegated to the BU228 agent.
- BU227 Companion Chat View (merge 7f4ea79), suite 1709 passed.
- BU223 Companion Window Shell (merge f000141), suite 1704 passed / 5 skipped. Run full suite as `pytest tests --ignore=tests/test_summary.py` (bare pytest also collects .claude/worktrees).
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


## 2026-12-07 — Cloud and mobile archived
Owner decision: hold every cloud and mobile BU; concentrate on the current desktop app. BU206–BU212 and BU214–BU222 moved to docs/build_plan/next_phase/ with Status `Archived — Next Phase (Cloud & Mobile, on hold)`; roadmap phases 6–7 labelled ARCHIVED. BU213 (Done) stays active. Coordinators must not schedule them.
