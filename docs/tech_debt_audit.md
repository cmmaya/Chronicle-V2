# Tech-debt audit — 2026-12-19

Read-only sweep of `src/` (≈63k lines, 1,924 tests) on `parakeet-migration` at `89439ad`.
Method: duplicated module-level helpers, the preferences/LLM/styling plumbing, dynamic SQL,
data-deleting code paths, swallowed exceptions, file sizes. Not a line-by-line review.

## 1. Critical / should-fix

| # | Severity | Finding | Where |
|---|---|---|---|
| C1 **Fixed (BU269)** | **High** (narrow trigger) | `_store_preference` writes `preferences.json` **non-atomically** (`open(path, 'w')`), from the background job thread, and if the read fails it starts from `{}`, so one bad read **wipes every setting** except the one key. BU119 fixed this in `window.py` but not here. Today the only caller is the one-off compact-model check (AVX-VNNI CPUs only), so it rarely happens. If it does, all of the user's settings are gone. | `src/app/session_manager.py:473` |
| C2 **Fixed (BU269)** | Medium | **Five separate writers** of `preferences.json`, each doing read → modify → write the whole file: window (`_write_preferences`, atomic + fsync), setup wizard (`QSaveFile`), Google auth (`_update_prefs`, atomic, no fsync), session manager (C1), settings dialog via window. There is no lock and nothing is shared, so two writers close together can lose one write (for example the Google account e-mail saved during sign-in can be overwritten by a settings save). | see list |
| C3 (fixed in BU271) | Low–Medium | `Database.recreate_database()` deletes the DB and its WAL files. **No caller** anywhere. It is dead code whose only effect is deleting everything; remove it (or test-only it). | `src/storage/database.py:269` |
| C4 (fixed in BU271) | Low | Bare `except:` (catches KeyboardInterrupt/SystemExit) and 12 `except …: pass` blocks that hide errors, mostly in the assistant. | `src/assistant/service.py:748–826`, `session_resolver.py:231,251`, `window.py:7007,10189,10225` |
| C5 (fixed in BU271) | Low (repo hygiene) | `.venv/` (46 Windows files) is **tracked in git**; the working tree currently shows them deleted. `src/app/workspace/validation/` holds 68 tracked render/log files (4.6 MB) **inside `src/`**, so they ship in packaged builds. | repo root, `src/app/workspace/validation/` |

Checked and OK: all f-string SQL uses whitelisted columns/table names or `?` placeholders
(no injection); API keys and the Google refresh token live in the OS credential store
(`src/secrets.py`), not in `preferences.json`; the settings-dialog sample transcription runs off the UI thread.

## 2. Duplicated functionality

| # | Duplication | Copies | Fix |
|---|---|---|---|
| D1 **Fixed (BU269)** | **Preferences access**: ~12 modules open `preferences.json` themselves (`load_preference`, `_read_prefs`, `_audio_preference`, `voiceprints.preferences`, `engines`, `capture`, `mcp_server`, …) with different error handling and defaults. | 12 readers / 5 writers | One `src/preferences.py`: `read()`, `get(key, default)`, `update(**changes)` (atomic, locked). Fixes C1/C2 too. |
| D2 **Fixed (BU270)** | **"Call the AI and parse JSON"**: `default_call` copied 3×, all reaching into the *private* `SummaryGenerator._call_api`; `_parse_json`, `build_messages`, `parse_reply` 2×; `_clock` 3×. | study/generator, summarization/enhance, summarization/action_items | `src/ai/llm.py`: public `complete(messages, feature)` + `parse_json_list(reply, error_cls)`. |
| D3 | ~~**Three styling layers**~~ **Fixed in BU274**: `theme.py` (28 importers, 320 hex colours), `pixel_theme.py` + `pixel_widgets.py` (13 importers, 226 more hex colours), `ui_kit/editorial.py` (12 importers). Plus hard-coded colours in `window.py` (71), companion (39), settings (37). | 3 systems | Decide which is canonical (`theme` tokens), move pixel colours onto theme tokens, stop adding new hex literals. |
| D4 | Small helper twins: `_parse_iso` (companion/bridge, session_manager), `_source_html` (chat_presentation, study_dialog), `citation_line` (document_contract, screenshot_contract), `asset_path` (pixel_theme, paths), `_clip` (screenshots metadata/search), `read_settings`/`shared_cache` pattern (brief, calendar events). | 2× each | Fold into the owning module during the BUs above; no BU of their own. |

## 3. Structure (finding where to change things)

| File | Lines | Problem |
|---|---|---|
| `src/app/window.py` **Fixed (BU272, BU273: now ~1,180 lines; MainWindow = mixins in `src/app/main_window/`)** | 10,234 | 13 classes + `MainWindow` with ~490 methods: recording, sidebar, assistant threads, find, preferences, drag-drop all in one file. It is the main merge hotspot for both lanes. |
| `src/app/pixel_widgets.py` | 4,495 | Widget library + theme colours mixed. |
| `src/app/settings_dialog.py` **Fixed (BU273: ~330-line shell; cards in `src/app/settings/`)** | 3,718 | Every settings card in one file (hotspot). |
| `src/storage/database.py` | 3,379 | Schema/migrations + every query (hotspot). |
| `docs/current_state.md` | 158 KB | Meant as working memory; has become a second devlog. |
| `docs/devlog.md` | 209 KB | Should rotate into `archive_devlog.md`. |

## 4. Proposed Builder Units (behaviour-preserving)

Order matters: each one makes the next one smaller.

| BU | Title | Lane | Scope | Fixes |
|---|---|---|---|---|
| **BU269** | Preferences module + atomic writes | A | New `src/preferences.py`; move all readers/writers onto it; delete `_store_preference`. Tests: concurrent update keeps both keys; unreadable file never overwrites. | **C1, C2**, D1 |
| **BU270** | Shared AI completion + JSON parsing | B | `src/ai/llm.py`; study/enhance/action_items use it; `_call_api` stays private. | D2 |
| **BU271** | Repo hygiene & dead code | A | Untrack `.venv/`, move `workspace/validation/` to `docs/validation/` (or ignore it), remove `recreate_database`, replace bare/silent excepts with logged ones. | **C3, C4, C5** |
| **BU272** | Split `window.py` (part 1) | A | Move the helper classes (threads, `FindController`, `FolderSidebar`, delegates, `_Recording*`) to `src/app/main_window/`; move preference/recording methods to mixins. Only moves code, no behaviour change; full test suite must pass unchanged. | structure |
| **BU273** | Split `window.py` (part 2) + `settings_dialog.py` cards | B | One module per settings card / workspace area. | structure |
| **BU274** | One styling system | B | Pixel colours → `theme` tokens; lint test that fails on new hex literals outside `theme.py`. | D3 |
| **BU275** | Docs diet + code map | either | Cut `current_state.md` to ≤2 pages, rotate devlog, add `docs/code_map.md` (feature → module), AGENTS.md rule: update the code map when a BU adds a module. | docs |

BU269 is the only one with a user-visible risk today; do it first. BU271 is quick and safe.
BU272/273 should run when the other lane is not editing `window.py`.
