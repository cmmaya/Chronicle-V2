# Current State

Short working memory: keep it under 2 pages (`tests/test_bu275.py` fails above 15 KB). History lives in
`docs/archive_current_state.md` (the full file as of 2026-12-20) and `docs/devlog.md` /
`docs/archive_devlog.md`. Where code lives: `docs/code_map.md`. Statuses: `docs/build_plan/index.md`.

## In flight

- Tech-debt refactors BU269–BU275 (audit 2026-12-19, `docs/tech_debt_audit.md`) are all done on
  `parakeet-migration`; BU274 (one styling system) still needs the owner's visual check.
- BU170 (diarization real-session QA) is In Progress: live-app checks and packaged build still to do.
- Many feature BUs are "Done (owner check pending)" (BU175–BU205, BU223–BU238, BU241–BU265); the
  owner checks them in the real app. See the index.
- Owner corrections from 2026-12-14/21 (rebased onto the split modules on 2026-12-28): BU265 agenda
  refresh waits for SessionManager (startup crash fix); BU243 single/split arrangement shared across
  chats. Desktop checks pending.
- Cloud and mobile (BU206–BU222, except BU213) are archived for the next phase. Phase P (companion,
  BU223–BU230) is the product priority; keep the companion simple.

## Recent structure changes (read before editing these areas)

- **Preferences (BU269):** all settings go through `src/preferences.py` (`read`, `get`); secrets via
  `src/secrets.py`.
- **AI calls (BU270):** features ask the AI through `src/ai/llm.py` (`complete`, `parse_json_list`),
  which calls `SummaryGenerator.complete`; don't call `_call_api` directly.
- **Main window (BU272/273):** `MainWindow` in `src/app/window.py` is a set of mixins in
  `src/app/main_window/`; new window feature code goes in the matching mixin. `window.py` re-exports
  moved names; `PaneFocusController`/`FindController` stay in `window.py` (BU098/BU099 tests parse it).
- **Settings (BU273):** one file per card/page in `src/app/settings/`; `settings_dialog.py` is the shell.
- **Look (BU278):** clean themes use `theme.SPACE`/`RADIUS`/`FONT_SIZE`/`SHADOW`/`MOTION_MS`; write layout
  values as SPACE numbers or `theme.px('md', legacy)` (pixel keeps `legacy`); `tests/test_bu278.py` fails on
  off-scale literals in polished files. Helpers in `src/app/ui_kit/polish.py`; rules in
  `.claude/skills/qt-apple-polish/SKILL.md`. Owner visual check pending.
- **Colours (BU274):** every colour is a token in `theme.PALETTE` (`src/app/theme.py`); a new hex literal
  elsewhere fails `tests/test_bu274.py`. Light/dark come from `REMAP`.
- **Errors (BU271):** no bare/silent `except`; use `except Exception` + `logger.debug(..., exc_info=True)`.

- **BU276 verification:** Use `verify-bu` for BU acceptance checks and pre-review. The summary
  test now collects without a session database or provider. See the BU276 spec for full-suite
  and client invocation limits.

## Known issues and gotchas

- Real-hardware paths (mic/system devices, global hotkey, GPU, packaged build) are not covered by tests;
  they need the owner's machine.
- Live capture: PySide6 `QMetaObject.invokeMethod`/`Q_ARG` drops arguments beyond 3; use Qt signals
  with `Qt.QueuedConnection` to hop to the UI thread.
- One shared Parakeet model (`get_shared_engine`, idle-unloaded after 5 min); never load a second copy.
- `chronicle.db` uses per-thread connections + WAL and a `SCHEMA_VERSION` migration with automatic backup.
- Validation renders go to `docs/validation/` (BU243–245 tests write there).
- Docs are a merge hotspot when two agents work at once: pull right before editing, push right after.

## Desktop test baseline (BU277)

On `parakeet-migration` at `b27c501`, two clean-state Linux offscreen runs
each collected **2,005 tests** with **1,926 passed, 65 failed, 14 skipped and
0 errors**. Both runs had the same failed and skipped IDs. The runner denied
socket access, accounting for six IPC and OAuth loopback failures. See
[BU277](build_plan/BU277.md) for every affected node and
[setup](setup.md#reproduce-the-linux-offscreen-desktop-test-baseline) for the
command, environment and manual audio checks. Compare future runs against
these exact IDs in the same environment.
