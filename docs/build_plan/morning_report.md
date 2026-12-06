# Morning report — 2026-12-06

The run stopped at about 03:05 EST because both usage limits were reached. Codex is limited until 06:15 and Claude was at 88% of its 5-hour window, which resets at 06:20. Nothing can restart the coordinator automatically, because creating the hourly check-in task was refused by the permission check.

## Merged and pushed to parakeet-migration (12 BUs)
| BU | Commit | Notes |
|---|---|---|
| BU189 Folders and tags (data model) | 29127a7 | Schema v7 |
| BU196 Name the speakers | e813120, 1800ddd | Schema v8. Also changes the search indexer and asks your name in the setup wizard (with your permission) |
| BU187 MCP server | merge 28e523a | `chronicle --mcp`, read-only, off by default |
| BU172 Compress session audio | merge 3465a2e | |
| BU178 Cloud transcription engines | 8deff1a | Tested with mocks only |
| BU193 Custom templates | a92fa6f | Schema v9 |
| BU186 AI provider settings | merge 0a91970, fix 81009b1 | The fix resolves a key-function name clash with BU178 in `src/secrets.py` |
| BU194 Export sessions | b587397, b424c07 | |
| BU173 Use compressed audio everywhere | fb2b43d | The coordinator allowed small edits to the session_manager guard and a window tooltip |
| BU188 Claude Code / Codex settings page | 6ef4dc2 | |
| BU191 Live notepad | af8beca, 412408d | Schema v10 |

## Tests
After every merge, `pytest tests --continue-on-collection-errors --ignore=tests/test_summary.py` showed only the known pre-existing failures: test_assistant_service, test_openrouter_client, test_bu114/116/117/147/149/152, and 5 legacy files that fail to collect. `tests/test_summary.py` calls `exit(1)` at import and aborts pytest in the main folder, so leave it out.

## Paused, needs resuming (uncommitted work in Codex clones)
- **BU176 Lighter screenshots** (chronicle-codex3): nearly done and its 8 tests pass, but its status was never set. Resume with `codex exec resume 01a24a5b-2918-72a3-8307-ac8b599fa796`.
- **BU174 Audio retention** (chronicle-codex1): partial work, schema v11. Resume with `codex exec resume 01a24a5e-f1d0-7da0-ab76-cea8292140fe`.
- **BU179 Transcription settings**: failed at start with no changes and is back to Pending. Tell the next agent not to download anything; its agent tried to fetch espeak-ng packages.

## Owner checks now waiting for you (🟡)
- **BU186:** in Settings → AI on your Windows install, confirm your OpenRouter key and model were kept. Optional: test Ollama offline.
- **BU188:** enable the integration, paste the generated setup into Claude Code and Codex, and ask about a session. Also test from the packaged Windows app: its no-console build may lack the standard input/output streams MCP needs.
- **BU178:** with real Groq, OpenAI and Deepgram test keys, transcribe a short clip.
- **BU193:** check the template editor in Settings → Templates, then duplicate, edit, export and import a template and set a folder default.
- **BU194:** open exported files in Word, a PDF viewer and Obsidian.
- **BU191:** during a real call, use Ctrl+Shift+N to focus the notepad, check for typing lag and check the paragraph timestamps.
- **Optional (BU172/BU173):** after recording, confirm `audio/*.opus` and its index are created, and that Transcribe and Enable diarization work on a compacted session.

## Next
Resume BU176 and BU174, then start BU179, BU190, BU192, BU197 and BU198 (the next schema version after BU174 is v12). After that: BU180 (needs BU179), BU175 (needs BU174), BU199 (needs BU190).
