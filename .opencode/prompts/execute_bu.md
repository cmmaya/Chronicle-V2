Execute a Builder Unit.

Read ONLY:
- docs/current_state.md
- docs/devlog.md
- docs/build_plan/[BU_ID].md


Implement:
[BU_ID]

Rules:
- implement ONLY this BU
- follow Allowed Files strictly
- respect Out of Scope
- satisfy Definition of Done
- avoid future BUs
- avoid unrelated refactors
- preserve frozen decisions

After implementation:
1. update docs/current_state.md
2. update docs/features.md if users see a change
3. mark BU status
4. summarize changes
5. recommend next BU

Task is NOT complete until docs are updated.

Before starting: follow AGENTS.md ("Starting a BU", "Working with two AIs"): git pull --rebase,
pick and claim the BU from docs/build_plan/roadmap.md, commit and push small changes often.
