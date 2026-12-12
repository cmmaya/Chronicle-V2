# Morning report — Phase P (companion window), 2026-12-07

## Merged into `parakeet-migration` and pushed
| BU | Name | Built by | Merge / commits |
|---|---|---|---|
| BU223 | Companion Window Shell | Claude Opus (high) | e31f5ac, 88295d9, 06a7e25, ca2daa2 (flattened onto the branch) |
| BU227 | Companion Chat View | Claude Opus (low) | merge 7f4ea79 |
| BU225 | Companion Transcript View: Explain And Auto-Answer | Claude Opus (low) | merge 0b0af71 |
| BU224 | Companion-First Flow | Codex (gpt-6.2-sol, low) | merge 4bf9814 |
| BU226 | Companion Notes View With Enhance | Codex (gpt-6.2-sol, low) | merge d3d6d30 |
| BU228 | Custom Answer Modes | Claude Opus (low) | merge 7aa71e4 |
| — | Integration fix: auto-answer label was "Heard in meeting · Heard in meeting · HH:MM" | coordinator | 4dafd93 |

Not started (deferred by you): BU229, BU230 (corporate restyle, 🔴).
Failed / blocked: none.

## Tests
Full suite offline: **1745 passed, 5 skipped, 0 failed**
(`QT_QPA_PLATFORM=offscreen .venv312/bin/python -m pytest tests --ignore=tests/test_summary.py`).
Run pytest on `tests` explicitly: a bare `pytest` also collects agent worktrees under `.claude/worktrees/`.
Codex agents saw 6 socket failures and a PulseAudio collection error in their no-network sandbox; they don't
happen in the real checkout.

## Owner checks (🟡) — what to try in the companion
Compare with `docs/design/references/companion_layout_reference.webp`.

1. **BU223 shell** — `docs/design/screens/companion_idle.png`, `companion_recording.png`,
   `companion_recording_synthwave.png`
   - Open it next to a Meet/Zoom call on Windows (main window **Companion** button or Ctrl+Shift+K): docks
     right at ~420×760, remembers position after you move it.
   - Start records at once (no pop-up), button turns red with a timer; Stop goes back to idle without freezing.
   - Click the title to rename; the OS window title follows.
   - Close while recording → "Keep recording in the background?" with Keep recording as default.
   - Pin button and Settings → General → Companion window → Keep on top; no flicker. Check Classic and Synthwave.
2. **BU224 flow** — `companion_stopped.png`
   - Launch with default settings: only the companion shows. Start, then **Home**: main window appears and
     recording continues. Start from the main window: the companion comes to the front.
   - Stop, then open Transcript: the just-ended session is still readable and notes editable.
   - Main window "Detach transcript/assistant" buttons now open the companion on Transcript/Chat.
   - Tray menu: Open Chronicle, Open companion, Start session, Quit.
   - Set Settings → General → "When Chronicle opens" = Main window and "When a session starts" = Keep the main
     window in front; relaunch and start: old behaviour.
3. **BU226 notes** — `companion_notes.png`
   - Type during a real call while live transcription runs: no lag. Focus-notes hotkey focuses the companion.
   - Enhance (enabled once there is transcript); keep typing while it runs; accept selected, then undo.
   - Close and reopen the companion: your text and edits are still there; switch to the main window's notes tab
     and back: same text, nothing overwritten.
4. **BU225 transcript** — `companion_transcript.png`
   - Bubbles follow the newest line; scroll up → "Jump to live".
   - Select a line → **Explain** → "Explain: …" answer in Chat. Do it while typing in Notes: stays on Notes,
     Chat icon gets a badge.
   - Say a question aloud ("When do we ship this?"): within ~10 s Chat shows "Heard in meeting · HH:MM" with the
     answer; the question's lines get a gold marker, its "?" opens the answer.
   - Settings → AI → "Companion auto-answers" off → no answers next session. With no AI key, the hint line shows.
5. **BU227 chat** — `companion_chat.png`
   - Ask in "Ask anything": the answer streams in Chat; Stop shows "Stopped." with Retry; no key/network → one
     plain line with Retry.
   - Switch to General, restart the app: still General. Click a cited time: jumps to Transcript and flashes it.
   - Close/reopen the companion in the same session: the conversation is still there.
6. **BU228 answer modes** — `companion_chat_modes.png`, `settings_answer_modes.png`
   - Settings → AI → Answer modes: add "Interview coach" (instructions, only Session transcript, Short), Try it.
   - The chip appears in the companion (5th mode on goes under "…"); answers follow the instructions.
   - "Use for auto-answers" on it: spoken questions get answered in that style.
   - Reorder: companion and main-window chips follow. The last mode can't be deleted; Reset restores a built-in.
   - `settings_answer_modes.png` was rendered without the app theme (dark checkbox labels): check the real look.

## Notes
- Stop on a chat answer discards the reply, but a request already sent still completes (the service can't be
  interrupted); nothing further is sent.
- The old detached transcript/assistant dialogs are still in the code but unreachable (cleanup is a later BU).
- No schema change in Phase P (still v14).
