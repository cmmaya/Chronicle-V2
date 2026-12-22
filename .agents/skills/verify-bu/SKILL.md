---
name: verify-bu
description: Verify or review a Chronicle Builder Unit against its specification, including acceptance tests, scope, regressions, and desktop owner checks.
---

# Verify a Chronicle Builder Unit

1. Use the supplied BU ID. Infer it from `docs/current_state.md` only if exactly one BU is active. Read the spec's Allowed Files, dependencies, Definition of Done or acceptance checks, and owner checks. Compare the BU's diff with its starting revision and identify pre-existing edits separately. In review mode, report findings to the builder and leave their files and status alone.
2. Map each criterion to observable evidence. Use `docs/code_map.md` to locate the normal entry point, then start with the BU's tests and adjacent regressions. Run `python -m pytest` with the environment documented in `AGENTS.md`. For intermittent failures, reproduce the failure or locate the first incorrect state before proposing a fix.
3. For PySide6 changes, follow neighboring offscreen pytest cases and use `tests/theme_harness.py` where applicable. Exercise the changed interaction at the applicable viewport sizes or themes. Record physical audio, native window behavior, and calendar sign-in as owner checks when they cannot be exercised.
4. Use temporary database and preference paths with synthetic or explicitly approved fixtures. Substitute provider, credential, and device calls where appropriate. At closeout, attempt the broader suite per `AGENTS.md` and compare with the baseline in `docs/current_state.md`. Include commands, pass/fail/skip counts, collection blockers, and evidence for any failure classified as pre-existing.
5. Give every criterion a result of passed, failed, blocked, or needs owner check. Include the next action for each unresolved item. The builder owns roadmap and status updates during closeout.
