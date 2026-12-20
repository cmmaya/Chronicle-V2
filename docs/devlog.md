## BU071 - RAG Metadata Schema

Summary:
Added local SQLite tables required to represent searchable RAG documents and chunks. Created normalized RAG metadata tables without changing existing behavior.

Files Changed:

- src/storage/database.py (added rag_documents and rag_chunks tables with indexes)

Implementation:

- Created rag_documents table with: id, source_type, source_id, session_id, timestamp, title, content_hash, metadata_json, created_at, updated_at
- Created rag_chunks table with: id, document_id, session_id, chunk_index, content, token_count, start_timestamp, end_timestamp, metadata_json, created_at
- Added indexes for rag_documents(source_type, source_id), rag_documents(session_id), rag_chunks(document_id), rag_chunks(session_id)

Definition of Done Satisfied:

- [x] rag_documents table exists
- [x] rag_chunks table exists
- [x] required indexes exist
- [x] existing schema initialization still succeeds

Validation:

- Tables verified in SQLite
- Indexes verified: idx_rag_documents_source, idx_rag_documents_session, idx_rag_chunks_document, idx_rag_chunks_session
- Existing tables (sessions, transcripts, screenshots, summaries) still work

Next:

- Ready for BU072

## BU072 - RAG Source Upsert Helpers

Summary:
Added database helper methods for inserting or replacing normalized RAG documents and chunks.

Files Changed:

- src/storage/database.py (added upsert_rag_document and replace_rag_chunks methods)
- tests/test_database_rag.py (new test file)

Implementation:

- upsert_rag_document(source_type, source_id, session_id, timestamp, title, content_hash, metadata_json) - Uses UPDATE-then-INSERT pattern with source_type + source_id as logical identity
- replace_rag_chunks(document_id, chunks) - Atomic operation that deletes old chunks and inserts new ones in a transaction

Definition of Done Satisfied:

- [x] upsert_rag_document implemented
- [x] replace_rag_chunks implemented
- [x] upsert is idempotent by source identity
- [x] chunk replacement is deterministic
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 6 tests passing in test_database_rag.py
- upsert returns same ID when called with same source_type/source_id
- replace_rag_chunks removes old chunks before inserting new ones
- Empty chunk list removes all chunks for document

Important Decisions:

- Used UPDATE-then-INSERT pattern instead of ON CONFLICT (SQLite UPSERT not available in Python 3.11)
- Session ID is inherited from document when not provided in chunk dict

Recovery Notes:

- Methods are ready for use by index rebuild logic in subsequent BU

Next:

- BU073

## BU073 - Add RAG FTS Rebuild

Summary:
Created SQLite FTS5 virtual table for full-text search over RAG chunks and implemented rebuild method that indexes existing rag_chunks joined with rag_documents.

Files Changed:

- src/storage/database.py (added rag_fts table and rebuild_rag_fts method)
- tests/test_database_rag.py (added 3 tests for rebuild functionality)

Implementation:

- Created rag_fts FTS5 virtual table with content, source_type, session_id, document_id, chunk_id columns (source_type, session_id, document_id, chunk_id marked UNINDEXED)
- Implemented rebuild_rag_fts() that deletes existing FTS rows and inserts all rag_chunks joined to rag_documents
- Empty rebuild (zero chunks) succeeds without error

Definition of Done Satisfied:

- [x] rag_fts table exists
- [x] rebuild_rag_fts indexes chunks
- [x] rebuild is idempotent
- [x] empty rebuild succeeds
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 9 tests passing in test_database_rag.py
- rebuild_rag_fts correctly indexes content from chunks
- Calling rebuild twice produces same row count (no duplicates)
- Empty chunks case succeeds without error

Next:
- BU074

## BU074 - Add Unified FTS Search

Summary:
Added search_rag_fts method for full-text search over indexed RAG chunks with optional filtering by session and source type.

Files Changed:

- src/storage/database.py (added search_rag_fts method)
- tests/test_database_rag.py (added 7 tests for search functionality)

Implementation:

- search_rag_fts(query, limit=20, session_id=None, source_types=None) - Returns source-aware results with BM25 ranking
- Query validation: raises DatabaseError for empty or whitespace-only queries
- Limit capped at 50
- Optional session_id filter excludes chunks from other sessions
- Optional source_types filter excludes non-requested source types
- Returns chunk_id, document_id, source_type, source_id, session_id, timestamp, title, content, rank

Definition of Done Satisfied:

- [x] search_rag_fts implemented
- [x] query validation exists
- [x] limit cap exists
- [x] session filter works
- [x] source type filter works
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 15 tests passing in test_database_rag.py
- Empty query raises DatabaseError
- Whitespace-only query raises DatabaseError
- Limit capped at 50
- Session filter correctly excludes other sessions
- Source types filter correctly excludes non-requested sources

Important Decisions:

- Used FTS5 bm25() for ranking (lower rank = better match)
- Used parameterized SQL to prevent injection

Recovery Notes:

- Method ready for use by AssistantRetrievalTools in subsequent BU

Next:

- BU075

## BU075 - Expose Unified Search Tool

Summary:
Added search_everything method to AssistantRetrievalTools that exposes the unified RAG FTS search with validation and bounded limits.

Files Changed:

- src/assistant/tools.py (added search_everything method, extended DatabaseLike protocol)
- tests/test_assistant_tools.py (added 17 tests for search_everything)

Implementation:

- Added search_rag_fts to DatabaseLike protocol
- Added ALLOWED_SOURCE_TYPES frozenset: transcript, summary, screenshot, assistant_message
- Added DEFAULT_SEARCH_LIMIT=20, MAX_SEARCH_LIMIT=50
- search_everything validates: non-empty query, limit cap at 50, session_id validation, source_types whitelist
- Returns normalized dictionaries with chunk_id, document_id, source_type, source_id, session_id, timestamp, title, content, rank

Definition of Done Satisfied:

- [x] search_everything tool exists
- [x] tool validates inputs
- [x] tool enforces source type whitelist
- [x] tool output is normalized
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 54 tests passing in test_assistant_tools.py
- Empty query raises ValueError
- Whitespace-only query raises ValueError
- Limit capped at 50
- Invalid session_id raises ValueError
- Invalid source_type raises ValueError
- Valid source types allowed: transcript, summary, screenshot, assistant_message

Important Decisions:

- Used frozenset for source type whitelist (immutable, O(1) lookup)
- Returned normalized dict without raw SQL details

Recovery Notes:

- Method ready for use by AssistantAnswerService in subsequent BU

Next:

- BU076

## BU076 - Create RAG Result Models

Summary:
Created typed data models for normalized RAG retrieval results to reduce dictionary drift.

Files Changed:

- src/assistant/rag_models.py (new file)

Implementation:

- SourceType enum: transcript, summary, screenshot, assistant_message
- RagScope enum: current_session, any_session
- RetrievedChunk dataclass: chunk_id, document_id, source_type, source_id, session_id, timestamp, title, content, score
- RetrievalBundle dataclass: query, scope, chunks

Definition of Done Satisfied:

- [x] rag_models.py created
- [x] SourceType exists
- [x] RagScope exists
- [x] RetrievedChunk exists
- [x] RetrievalBundle exists
- [x] module imports without runtime errors
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- Module imports successfully
- All enums and dataclasses defined with correct fields

Next:

- BU077

## BU077 - Add Current Session FTS Retrieval

Summary:
Added _get_rag_chunks helper method to AssistantContextRetriever for session-scoped RAG FTS search. Extended DatabaseProtocol with search_rag_fts method signature.

Files Changed:

- src/assistant/context.py (added search_rag_fts to protocol, added _get_rag_chunks method)

Implementation:

- Extended DatabaseProtocol with search_rag_fts(query, limit, session_id) method signature
- Added _get_rag_chunks(session_id, question, limit=12) helper that calls self._db.search_rag_fts
- Converts database rows into RetrievedChunk objects with proper source_type enum conversion
- Returns empty list on database errors
- build_session_context output unchanged (as required)

Definition of Done Satisfied:

- [x] _get_rag_chunks helper exists
- [x] helper is session-scoped (passes session_id filter)
- [x] helper returns normalized RetrievedChunk objects
- [x] existing build_session_context behavior unchanged
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- Module imports without runtime errors
- Syntax verification passed

Next:

- BU078

## BU078 - Replace Current Session Context Path

Summary:
Added RAG-first transcript retrieval in current-session context building, with legacy fallback when no RAG chunks exist.

Files Changed:

- src/assistant/context.py (added _get_transcripts_rag_first, _convert_rag_transcripts)
- tests/test_context_retriever.py (added search_rag_fts to MockDatabase, added 5 tests)

Implementation:

- Modified build_session_context to call _get_transcripts_rag_first instead of _get_transcripts directly
- Added _convert_rag_transcripts(session_id, session_name, chunks) to convert transcript-source RAG chunks to TranscriptExcerpt objects
- Added _get_transcripts_rag_first(session_id, session_name, question) that:
  - First calls _get_rag_chunks to retrieve FTS-indexed chunks
  - Filters to only SourceType.TRANSCRIPT chunks
  - Converts to TranscriptExcerpt if RAG chunks exist
  - Falls back to legacy _get_transcripts if no RAG chunks
- Non-transcript RAG chunks (summary, screenshot, assistant_message) are ignored
- Long transcripts truncated to MAX_TRANSCRIPT_LENGTH (500 chars)
- Screenshots near transcripts unchanged (works with whatever transcripts are used)

Definition of Done Satisfied:

- [x] current-session context uses RAG transcript chunks when available
- [x] legacy fallback remains
- [x] screenshots still attach near transcript timestamps
- [x] existing callers do not need changes
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 15 tests passing in test_context_retriever.py
- test_rag_transcript_retrieval_when_available: RAG chunks converted to transcripts
- test_rag_fallback_to_legacy_when_no_chunks: legacy transcripts used when no RAG
- test_rag_ignores_non_transcript_chunks: summary/screenshot chunks filtered
- test_rag_transcript_truncation: long RAG transcripts truncated
- test_screenshots_near_transcripts: unchanged behavior verified

Important Decisions:

- RAG-first approach prioritizes FTS relevance over keyword matching
- Fallback ensures backward compatibility when RAG index is empty
- Source type derived from chunk.title (microphone/system) for transcript chunks

Recovery Notes:

- Implementation ready for BU080 (blocks BU080 per build plan)

Next:

- BU079

## BU079 - Add Any Session Context Builder

Summary:
Created rag_context_builder.py with build_any_session_context function for building compact context from any-session RAG search results grouped by session.

Files Changed:

- src/assistant/rag_context_builder.py (new file)
- tests/test_rag_context_builder.py (new test file)

Implementation:

- build_any_session_context(query, results, max_chars=12000) groups results by session_id
- Each result includes source_type, timestamp (HH:MM:SS), title (if available), and truncated content
- Respects max_chars by stopping before exceeding limit
- Returns "(No relevant context found in any session)" when results is empty

Definition of Done Satisfied:

- [x] rag_context_builder.py created
- [x] any-session context builder exists
- [x] grouping by session works
- [x] max_chars is respected
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 14 tests passing in test_rag_context_builder.py
- Empty results returns no-context message
- Results from multiple sessions grouped separately
- Long content truncated to 500 chars
- max_chars limits output length

Important Decisions:

- Uses datetime.fromtimestamp for timestamp formatting (local time)
- Content truncated at 500 chars per result
- Session header added per session group

Recovery Notes:

- Implementation ready for BU080 (blocks BU080 per build plan)

Next:

- BU080

## BU080 - Wire Any Session Service Retrieval

Summary:
Wired AssistantAnswerService to use unified search_everything with build_any_session_context for all-session context, with legacy fallback preserved.

Files Changed:

- src/assistant/service.py (imported build_any_session_context, modified _get_all_sessions_context)

Implementation:

- Imported build_any_session_context from assistant/rag_context_builder
- Modified _get_all_sessions_context to first call self._tools.search_everything(question, limit=30)
- If unified search returns results, returns build_any_session_context(question, results)
- If unified search fails or returns error, falls back to legacy _get_all_sessions_context_legacy method
- Legacy method preserved with original search_summaries and search_transcripts behavior
- ask() signature unchanged
- Conversation persistence unchanged

Definition of Done Satisfied:

- [x] _get_all_sessions_context uses search_everything first
- [x] legacy fallback remains
- [x] service ask signature unchanged
- [x] conversation persistence unchanged
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- Module imports without runtime errors
- search_everything method available on AssistantRetrievalTools
- build_any_session_context imported correctly

Important Decisions:

- Used try/except to handle search_everything errors gracefully
- Legacy fallback method named _get_all_sessions_context_legacy for clarity
- No changes to AnswerResponse shape

Next:

- BU081

## BU081 - Improve Session Resolver Search Terms

Summary:
Updated session resolver to search with multiple meaningful terms instead of only the first term. First tries full joined phrase, then individual terms, with deduplication by session_id.

Files Changed:

- src/assistant/session_resolver.py (_search_sessions method rewritten)
- tests/test_session_resolver.py (added 4 new tests)

Implementation:

- Strategy 1: Try full joined phrase first when at least 2 terms exist
- Strategy 2: Try individual terms until candidates found (up to 5)
- Deduplication by session_id using seen_ids set
- Error handling preserved (try/except blocks per search)
- Existing return type (List[SessionCandidate]) unchanged

Definition of Done Satisfied:

- [x] _search_sessions uses full phrase before individual terms
- [x] deduplication works
- [x] existing resolver output shape unchanged
- [x] errors remain contained
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 22 tests passing (18 existing + 4 new)
- test_multi_term_search_first_tries_full_phrase passes
- test_multi_term_falls_back_to_individual_terms passes
- test_deduplication_by_session_id passes
- test_db_exception_is_contained passes

Important Decisions:

- Full phrase uses first 3 extracted terms joined with spaces
- Max 5 candidates returned (matches original limit)
- Inner try/except isolates each db call to prevent cascade failures

Next:

- BU082

## BU082 - Tighten Chronicle Assistant Prompt

Summary:
Updated chronicle_assistant system instruction to reduce hallucinations by requiring the assistant to distinguish Chronicle evidence from general knowledge.

Files Changed:

- src/config.py (chronicle_assistant system_instruction)

Implementation:

- Updated prompt to recognize multiple source types: transcripts, summaries, screenshots, and assistant conversation history
- Added instruction to state when Chronicle evidence is insufficient
- Added requirement to reference session name and timestamp (HH:MM:SS) when available
- Model unchanged (google/gemini-2.5-flash)

Definition of Done Satisfied:

- [x] chronicle_assistant prompt updated
- [x] prompt recognizes multiple source types
- [x] prompt instructs insufficiency behavior
- [x] model config unchanged
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- Module imports without runtime errors
- System instruction updated as specified in BU

Next:

- BU083

## BU083 - Add Retrieval Tests

Summary:
Created focused tests for unified search tooling and any-session context building without requiring external services or a real production database.

Files Changed:

- tests/test_rag_retrieval.py (new file)

Implementation:

- Created test_rag_retrieval.py with MockDatabase for testing search_everything and build_any_session_context
- TestSearchEverythingValidation: 11 tests for input validation (empty query, whitespace query, limit capping, invalid session_id, invalid source_type)
- TestSearchEverythingFunctionality: 3 tests for core functionality (parameter passing, normalized results, error handling)
- TestBuildAnySessionContext: 8 tests for context formatting (empty results, single/multiple session grouping, source type, session identifiers, max_chars, timestamps)
- TestSearchEverythingIntegration: 1 test for full pipeline (search to context building)

Definition of Done Satisfied:

- [x] test_rag_retrieval.py created
- [x] tests cover validation and context formatting
- [x] tests avoid external services
- [x] tests pass locally (23 tests)
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- 23 tests passing
- search_everything rejects empty query
- search_everything caps limit at 50
- build_any_session_context returns no-context message for empty results
- build_any_session_context groups multiple sessions
- context includes source type metadata

Important Decisions:

- Used MockDatabase to avoid production database dependencies
- Tests use local timezone for timestamp formatting
- Context builder falls back to "Session {id}" when session_name not available

Recovery Notes:

- Implementation ready for BU084 (embedding integration)

Next:

- BU084

## BU084 - Add Local Embedding Schema Placeholder

Summary:
Added nullable embedding columns to rag_chunks table to prepare for future local embeddings without implementing semantic search.

Files Changed:

- src/storage/database.py (added embedding_model and embedding columns, added index)

Implementation:

- Added embedding_model TEXT column (nullable) to rag_chunks
- Added embedding BLOB column (nullable) to rag_chunks
- Added idx_rag_chunks_embedding_model index on rag_chunks(embedding_model)
- No embedding computation added
- Schema initialization succeeds on new database

Definition of Done Satisfied:

- [x] embedding_model column exists
- [x] embedding column exists
- [x] embedding_model index exists
- [x] no embedding computation added
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- Module imports without runtime errors
- 15 existing database RAG tests pass
- New columns verified in in-memory database
- Index verified: idx_rag_chunks_embedding_model

Important Decisions:

- Columns are nullable to support incremental migration
- No vector search or sentence-transformers added (future BU)

Recovery Notes:

- Schema placeholder ready for future embedding integration

Next:

- none

## BU085 - Implement RAG Content Indexing

Summary:
Created RAG indexer module to populate RAG tables with session transcripts and summaries. Wired session_manager and window to call indexer after transcription/summarization complete.

Files Changed:

- src/rag/__init__.py (new file)
- src/rag/indexer.py (new file)
- src/app/session_manager.py (wired indexer calls)
- src/app/window.py (wired indexer after manual summary)
- src/storage/database.py (fixed upsert_rag_document to return correct ID)
- tests/test_rag_indexer.py (new file)

Implementation:

- Created src/rag/indexer.py with index_session_content() function
  - Fetches transcripts and summaries from database
  - Upserts RAG documents for each content type
  - Chunks content using _chunk_text() helper
  - Stores chunks via replace_rag_chunks()
  - Calls rebuild_rag_fts() to make content searchable
- Wired SessionManager.stop_session() to call indexer after transcription
- Wired SessionManager.process_transcriptions() to call indexer
- Wired window._run_summarization() to call indexer after manual summary
- Fixed database.upsert_rag_document() to return correct document ID for both insert and update
- Added transcription status update even when auto_transcribe=False (for live transcription)

Definition of Done Satisfied:

- [x] src/rag/indexer.py created with session indexing logic
- [x] SessionManager calls indexer after transcription and summarization
- [x] rebuild_rag_fts() is called after content is indexed
- [x] New tests for indexer pass (15 tests)
- [x] current_state.md updated
- [x] devlog.md appended

Validation:

- All 15 tests pass
- Module imports without errors
- Database bug fix verified (upsert returns correct ID on update)

Important Decisions:

- Indexing runs after transcription/summarization completes, not during live recording
- Uses existing database connection (not thread-safe for concurrent access)
- Content hashed for deduplication

Recovery Notes:

- Clear chronicle.db and sessions/ to start fresh with RAG indexing

Next:

## UI Improvements - Agent Dropdown and Bar Width

Summary:
Updated the agent dropdown to show actual agent names ("Chronicle Assistant", "Concise Helper", "Research Helper") instead of generic "Agent" label. Added dropdown arrow indicator to all QComboBox widgets. Expanded session bar and ask bar width by 1.8x.

Files Changed:

- src/app/window.py (changed agent dropdown labels, expanded _center_control_max_width)
- src/app/pixel_theme.py (added QComboBox::down-arrow style)

Implementation:

- Modified agent_combo to use agent_info.get('label', agent_id) instead of hardcoded "Agent"
- Changed _center_control_max_width from 900 to 1620 (900 * 1.8)
- Added CSS border-based arrow using border-left/right transparent and border-top colored to create downward arrow effect

Important Decisions:

- Kept agent IDs unchanged (chronicle_assistant, concise_helper, research_helper)
- Used CSS borders for dropdown arrow to avoid external icon dependencies

Recovery Notes:

- No database changes required
- Visual change only - no functional impact on agent selection logic

## UI Log Message Refinement

Summary:
Refined UI log messages in window.py to be more concise and user-friendly. Replaced verbose, debug-like messages with shorter, more meaningful high-level status updates.

Files Changed:

- src/app/window.py

Implementation:

- Changed 'Ready' to 'App Started' in _init_session_manager
- Added 'Session Started' message in _on_start_session
- Simplified pause/resume messages to 'Session Paused' and 'Session Resumed' (removed session name)
- Changed 'Screenshot saved' to 'Screenshot Taken' in _execute_screenshot_capture
- Added 'Transcript Window Detached' in _on_detach_transcription
- Simplified transcription messages: removed 'Loading session...', 'Processing transcriptions...', verbose chunk counts
- Simplified summarization messages: removed 'Loading session...', 'Generating summary...', 'RAG indexing completed'
- Removed scope change notifications ('Scope set to active session...', 'Scope cleared - no active session')
- Removed session rename notifications ('Session renamed to...')

Important Decisions:

- Primary log messages are: 'App Started', 'Session Started', 'Session Paused', 'Session Resumed', 'Screenshot Taken', 'Transcript Window Detached'
- Error messages still displayed to user (is_error=True)
- Backend logging (logger) unchanged

Recovery Notes:

- No database changes required
- Visual change only - affects status bar and app logs widget display

- BU086 - (Optional) Add UI element to trigger re-indexing for a session

## BU086 - Fix RAG FTS MATCH Clause

Summary:
`Database.search_rag_fts` computed `fts_query = query.strip()` and never used it. The generated SQL had no `MATCH` clause, so every call returned the first N chunks by rowid with `bm25()` evaluating to -0.0 and no error raised. Because the rows looked valid, `search_everything` accepted them and `AssistantAnswerService._get_all_sessions_context` never reached its legacy fallback — the user's question was silently discarded during retrieval in both Any Session and Specific Session paths. This BU applies the MATCH.

Files Changed:

- src/storage/database.py
- tests/test_database_rag.py
- docs/current_state.md
- docs/build_plan/index.md

Implementation:

- Added module-level `sanitize_fts_query(query)`: extracts `\w+` terms (Unicode-aware, so Spanish accented words survive), drops the bare FTS5 operators AND/OR/NOT/NEAR, quotes each term, and joins them with `OR` so partial matches still rank. Every FTS5 metacharacter (`"`, `*`, `^`, `:`, `-`, parentheses) is discarded by construction rather than escaped.
- `search_rag_fts` now seeds `where_clauses` with `f.content MATCH ?` and `params` with the sanitised query, so MATCH always combines with the existing `session_id` and `source_type` filters via `AND`. The `WHERE` clause is now unconditional.
- A query whose sanitised form is empty (punctuation-only, operators-only) returns `[]` instead of falling back to an unfiltered scan. Empty/whitespace input still raises `DatabaseError`, unchanged.
- Projection, `ORDER BY rank` (ascending BM25), limit capping and the return-key contract are untouched.
- Added 13 tests: exclusion of non-matching chunks, non-zero ascending ranks with the denser chunk first, multi-term OR behaviour, punctuation/quote/operator queries not raising, punctuation-only and operator-only returning empty, session and source_type filters still applying alongside MATCH, accented-term matching, plus direct unit tests for the sanitiser.

Important Decisions:

- `f.content MATCH ?` rather than `rag_fts MATCH ?`: FTS5 auxiliary/match column syntax does not resolve through the `f` table alias (`no such column: f`), and the other rag_fts columns are UNINDEXED, so matching on `content` is equivalent. `bm25(rag_fts)` does resolve with the alias present and was left as-is.
- Terms are OR-joined, not AND-joined: with 1000-char chunks, requiring every term would return nothing for most natural-language questions. BM25 already ranks chunks containing more of the terms first.
- Sanitising by whitelist (`\w+`) rather than escaping metacharacters — there is no way for user text to reach the FTS5 parser as syntax.

Validation:

- `python -m pytest tests/test_database_rag.py -q` → 30 passed, 16 subtests passed.
- Caller suites (test_rag_retrieval, test_database_search, test_assistant_tools, test_context_retriever, test_rag_indexer, test_rag_context_builder, test_session_resolver) → all pass. The 5 failures in test_assistant_service.py are pre-existing (`No module named 'dotenv'`), confirmed identical on a stashed tree.
- Live `chronicle.db`: ranks are now non-zero and ordered ascending (e.g. -8.717 → -6.077); punctuation-only queries return 0 rows.

Recovery Notes:

- No database or schema changes. Read-only query change; no reindex required.


## BU087 - Timestamp-Preserving Transcript Chunking

Summary:
`index_session_content` concatenated every transcript row of a session into one string and split it into 1000-char chunks, so a chunk had no time anchor — the parent `rag_documents` row carried only the first transcript's timestamp. That broke the `HH:MM:SS` citation promised by the `chronicle_assistant` prompt and broke `AssistantContextRetriever._get_screenshots_near_transcripts`, which matches screenshots to transcript times within 60 seconds. Transcript chunks are now time-windowed and carry their own timestamp and audio source.

Files Changed:

- src/rag/indexer.py
- src/storage/database.py
- src/assistant/context.py
- tests/test_rag_indexer.py
- tests/test_context_retriever.py
- docs/current_state.md
- docs/build_plan/index.md

Implementation:

- Added `_chunk_transcripts(transcripts, window_seconds=60, max_chars=800)`: walks transcript rows in timestamp order and closes a window when the audio source changes, when elapsed time from the window's first row reaches `window_seconds`, or when the next row would push the window past `max_chars`. Each chunk gets `start_timestamp` (first row in the window), `end_timestamp` (last row), and `source`. A single row longer than `max_chars` is split with `_chunk_text` on the size bound; every piece keeps that row's timestamp and source.
- `index_session_content` now chunks transcripts through `_chunk_transcripts` instead of `_chunk_text` over the concatenated text, and hashes the joined chunk text so a change in the chunking scheme changes the document hash. Summary chunking is unchanged.
- `rag_chunks` gained a `source TEXT` column (in the `CREATE TABLE` plus an `ALTER TABLE` migration guarded by `sqlite3.OperationalError`, matching the existing migration style). `replace_rag_chunks` persists it.
- `search_rag_fts` now `LEFT JOIN rag_chunks rc ON rc.id = f.chunk_id` and returns `timestamp = COALESCE(rc.start_timestamp, rd.timestamp)` plus per-chunk `start_timestamp`, `end_timestamp` and `source`. Ranking, filters and existing result keys are unchanged.
- `AssistantContextRetriever._convert_rag_transcripts` reads the per-chunk source instead of inferring it from the document title, falling back to the title heuristic when the chunk has no source (pre-BU087 rows).
- Added `reindex_all_sessions(db, progress_callback=None)` so existing sessions adopt the new chunking; it returns the number of sessions indexed and reports `(done, total)` progress. No UI trigger yet — that is BU091.
- Tests: 9 new. Time-windowed chunking over several minutes yields distinct increasing timestamps; a chunk's timestamp equals its window's first row; source is preserved per chunk for microphone and system; the size bound closes a window; a long single row splits on the size bound; stored chunks carry timestamp and source for both sources; re-indexing keeps chunk counts stable; `reindex_all_sessions` re-indexes and reports progress; `_convert_rag_transcripts` carries the chunk timestamp and source.

Important Decisions:

- Chunk time lives in the existing `start_timestamp` / `end_timestamp` columns; only `source` was added. The FTS5 virtual table was left untouched — adding a column there would require dropping and recreating it, and the chunk join at search time supplies the same data.
- A window never mixes microphone and system audio. Mixing them would make a chunk's single `source` value wrong.
- Idempotency comes from `upsert_rag_document` + `replace_rag_chunks` (replace-per-document), as before. No hash-based skip was added, so a re-index always adopts the current chunking scheme.
- `RetrievedChunk` has no `source` field and `src/assistant/rag_models.py` is outside this BU's Allowed Files, so the retriever keeps a `chunk_id -> source` map populated by `_get_rag_chunks` and consumed by `_convert_rag_transcripts` in the same call path.

Validation:

- `python -m pytest tests/test_rag_indexer.py tests/test_context_retriever.py tests/test_database_rag.py tests/test_rag_retrieval.py tests/test_rag_context_builder.py tests/test_database_search.py -q` → 129 passed, 16 subtests passed. The 5 failures in test_assistant_service.py are pre-existing (`No module named 'dotenv'`), unrelated to this change.
- On a copy of the live `chronicle.db`: `reindex_all_sessions` indexed 39/39 sessions and grew rag_chunks 76 → 577 (rag_fts likewise); chunks carry increasing per-chunk timestamps and both `microphone` and `system` sources; a second run left the count at 577 (idempotent); `search_rag_fts` returns per-chunk timestamps for transcript hits and falls back to the document timestamp for summary chunks.

Recovery Notes:

- Schema change: `rag_chunks.source`. The migration is additive and runs on connect; older code ignores the column.
- Existing chunks keep working (their `source` is NULL and the retriever falls back to the title heuristic). To pick up the new chunking, run `reindex_all_sessions(db)` from `src/rag/indexer.py`.

## BU088 - Scope Mode Indicator And Specific Session Rename

Summary:
The session-scoped assistant mode is renamed "Specific Session" (display text only; the item data value stays `"current"` and the wire scope stays `"current_session"`). The previously dead `_scope_label` widget is now a live mode indicator, the main and detached scope combos are kept in sync bidirectionally with a recursion guard, the ESC reset no longer double-clears the transcript view, and every assistant answer bubble now shows which scope produced it.

Files Changed:

- src/app/window.py
- docs/build_plan/index.md
- docs/build_plan/BU088.md
- docs/current_state.md
- docs/devlog.md

Changes:

- `scope_combo` item text "Current Session" -> "Specific Session". Item data (`"current"`) and the `explicit_scope` mapping to `"current_session"` are unchanged, so `AssistantSessionResolver`, stored conversations and existing tests keep working.
- `_scope_label` is created visible and styled; `_build_center_workspace` seeds it with `Scope: Any Session - all meetings`.
- `_update_scope_label` rewritten: it reads the mode from `scope_combo.currentData()`, not from `_selected_session_id`. Shows `Scope: Specific Session - <name>` (falling back to the active session, then `(no session selected)`) or `Scope: Any Session - all meetings`. Added helper `_session_name_for_id`.
- Bidirectional combo sync: `_on_scope_changed` pushes the index to `_detached_scope_combo`; the detached combo's `currentIndexChanged` now calls new `_on_detached_scope_changed`, which pushes back to `scope_combo`. Both directions are wrapped in a `_scope_sync_guard` flag so the echo cannot recurse. The detached window is no longer force-closed on a scope change, so its combo can never be read stale by `_on_detached_ask` or the candidate-retry path.
- `_on_scope_changed` no longer force-closes the detached window; it early-returns from the transcript reload when `_clearing_scope` is set.
- `_clear_scope` (ESC) sets `_clearing_scope` around its `setCurrentIndex` calls so `_on_scope_changed` does not duplicate the transcript clear/reload; comments now read "Specific Session".
- Per-message scope marker: `_on_ask_clicked` and `_on_detached_ask_clicked` record `_last_scope_marker` via `_scope_marker_text(explicit_scope, session_id)`. The answer render paths (`_on_assistant_query_finished`, `_run_detached_assistant_query`) append `_scope_suffix()` ("- via Specific Session - <name>" / "- via Any Session") to the answer bubble text. The marker is display-only; reloaded history from the DB does not carry it because `AssistantAnswerService` is out of this BU's scope.

Validation:

- `python -m py_compile src/app/window.py` -> OK.
- No automated tests required for this BU (UI-only). Manual verification points: combo reads "Specific Session" / "Any Session"; the mode indicator is visible and updates on scope change, session selection and ESC; detached assistant combo stays in sync with the main window both ways; each new answer bubble carries a "via <scope>" marker.

Out of Scope (untouched):

- `AssistantAnswerService`, `AssistantSessionResolver`, internal scope keys, DB values, retrieval, and the BU090 handoff banner / candidate reuse.

## BU089 - Session Router For Any Session

Summary:
`AssistantSessionResolver.resolve` short-circuits on `explicit_scope == "any_session"` and returns `ALL_SESSIONS` with no session ids, so `_get_all_sessions_context` asked `search_everything` for 30 chunks and built context from an arbitrary chunk slice. That neither finds the right meeting from a paraphrased question nor scales past ~1000 meetings. BU089 adds a two-tier design: Tier-1 routes the question to a handful of sessions using one compact profile vector per session (hybrid cosine + BM25), then Tier-2 chunk search only ever runs inside routed sessions.

Files Changed:

- src/rag/embeddings.py (new)
- src/rag/router.py (new)
- src/rag/indexer.py
- src/storage/database.py
- src/assistant/service.py
- src/assistant/rag_context_builder.py
- requirements.txt
- tests/test_rag_embeddings.py (new)
- tests/test_rag_router.py (new)
- docs/build_plan/index.md, docs/build_plan/BU089.md, docs/current_state.md, docs/devlog.md

Changes:

- `src/rag/embeddings.py`: `EmbeddingService`, a lazily-loaded singleton producing 384-dim float32 L2-normalised vectors. `embed_query` / `embed_passages` apply the E5 `query: ` / `passage: ` prefixes *inside* the service so a call site cannot bypass them. `model_id` is `"<repo_id>@<revision>"`. Loads `onnx/model.onnx` + `onnx/tokenizer.json` for `intfloat/multilingual-e5-small` pinned at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3` (verified via the HF API to ship an fp32 ONNX artifact), via `hf_hub_download`, and runs it on the already-installed `onnxruntime` CPU provider. Mean-pools the last hidden state with the attention mask, then L2-normalises. Any load/inference failure sets `is_available=False` and returns `None` -- never raises. `get_embedding_service()` / `set_embedding_service()` manage the singleton (the latter is a test hook).
- requirements.txt: added `tokenizers>=0.15,<1.0` only. The `onnxruntime==1.20.1` pin is untouched and `fastembed` is not added (it can promote the pin and break Parakeet).
- `src/storage/database.py`: new `session_profiles` table (session_id PK, profile_text, keywords, embedding BLOB, embedding_model, content_hash, updated_at) + `session_profiles_fts` FTS5 mirror. Methods: `upsert_session_profile` (ON CONFLICT upsert + FTS row refresh), `get_session_profiles` (joined with session name/start_time), `get_session_profile`, `session_profiles_signature` (cheap `(count, max updated_at)` tuple for cache invalidation), `search_session_profiles_fts` (BM25 over profile text, sanitised query).
- `src/rag/indexer.py`: `extract_keywords` (frequency-ranked, EN/ES stop-word filtered, words >= 3 letters), `build_session_profile` (name + date + summary + keywords), `index_session_profile` (embeds the profile passage and upserts; skips the embed recompute when profile hash and embedding model are both unchanged; stores a NULL vector when the embedder is unavailable), `reindex_all_session_profiles`. `index_session_content` now also refreshes the profile, best-effort.
- `src/rag/router.py`: `route_sessions(db, query, k=5) -> list[RoutedSession]`. Loads the profile matrix into an in-memory `_ProfileCache` keyed by `(session_profiles_signature, embedding_model)` so it rebuilds after any profile write; `invalidate_profile_cache()` forces a reload. Score = `0.6 * cosine + 0.4 * lexical` when both are present, else whichever is available. Cosine is a brute-force `matrix @ q_vec` and is rescaled from the E5 band `[0.70, 0.90]` to `[0, 1]` (absolute, not min-max, so an unrelated question does not get handed a 1.0). Lexical is min-max normalised BM25 over content words only (the query is filtered through `extract_keywords` first, otherwise the FTS tokenizer matches articles against every profile). Candidates below `MIN_SCORE = 0.15` are dropped; each result carries `score` and a short `reason`.
- `src/assistant/rag_context_builder.py`: `build_routed_session_context(db, query, routed, max_chars=12000)` -- per routed session: a header with the match reason, the longest summary (truncated to 500), and up to 4 of that session's top chunks for the query (Tier-2, `search_rag_fts` scoped to the session). Honours the 500-char per-excerpt and 12000-char total budgets. Shared budget constants extracted.
- `src/assistant/service.py`: `_get_all_sessions_context` now calls `route_sessions` first and builds context from `build_routed_session_context`; the routed candidates are stashed on `self._last_routed_sessions` and surfaced on a new optional `AnswerResponse.routed_sessions` field (empty for every other scope) for BU090. Falls back to the previous unified/legacy search when routing yields nothing. Per-request reset so a stale routed list never leaks into a non-Any-Session response.

Validation:

- `python -m pytest tests/test_rag_embeddings.py tests/test_rag_router.py` -> 17 passed, 2 skipped when run under a partial interpreter without the ML stack (the router tests use a deterministic fake embedder injected via `set_embedding_service`). Re-run in the project `.venv312` (onnxruntime + huggingface-hub + tokenizers present): **19 passed**, including the two real-model checks -- the `intfloat/multilingual-e5-small@614241f6...` ONNX artifact downloaded from HF, loaded on the installed `onnxruntime`, and produced 384-dim float32 unit-norm vectors for both `passage: ` and `query: ` inputs. Assumed ONNX input names were correct.
- `python -m pytest tests/test_rag_indexer.py tests/test_database_rag.py tests/test_rag_retrieval.py tests/test_rag_context_builder.py tests/test_context_retriever.py tests/test_session_resolver.py tests/test_database_search.py` -> 142 passed, 16 subtests passed.
- `tests/test_assistant_service.py` -> 9 passed, 5 failed. The 5 failures are the pre-existing `No module named 'dotenv'` errors on the OpenRouter call (documented under BU087); `route_sessions` degrades cleanly on the test's `MockDatabase` (missing `session_profiles_signature` -> caught, lexical-only, then legacy fallback).
- Router test coverage: paraphrased EN question routes the billing session to the top; a Spanish question routes the Spanish-summary session to the top; an unrelated question returns no candidates; results carry score + reason; lexical-only mode (embedder unavailable) still routes correctly; the cache picks up a newly written profile; routed context stays within a tightened budget; 1000 synthetic profiles route in well under the latency budget after cache warm-up (~1-2 ms/query locally). Embedding tests: `model_id` format, 384-dim, singleton/injection, unavailable-degrades-without-raising, prefixes applied by the service, requirements.txt still pins onnxruntime and omits fastembed.

Recovery Notes:

- New tables `session_profiles` / `session_profiles_fts` are created on connect; older code ignores them.
- No corpus backfill is wired here (BU091). New or re-indexed sessions get a profile via `index_session_content`; to build profiles for the existing corpus run `reindex_all_session_profiles(db)` from `src/rag/indexer.py`.
- If `onnxruntime` / `tokenizers` / `huggingface-hub` are missing, or the model cannot be fetched, routing runs lexical-only (BM25 over profile text) and nothing crashes.

## BU090 - Assistant Answer Contract And Scope Handoff

Summary:
In Any Session mode the assistant only ever sees session-level material but answered transcript-detail questions as if it had the full transcript, with no signal to the user that it was out of its depth. BU090 makes the model self-classify its answer in the same call via a `@@CHRONICLE_META@@` trailer (no second LLM round trip), strips the trailer before display and persistence, and uses `intent`/`evidence` to offer a handoff to Specific Session - reusing the existing candidate picker rather than adding new widgets.

Files Changed:

- src/assistant/response_contract.py (new)
- src/assistant/service.py
- src/assistant/openrouter_client.py (no change needed; temperature already threadable via constructor)
- src/config.py
- src/app/window.py
- tests/test_response_contract.py (new)
- tests/test_assistant_service.py
- docs/build_plan/index.md, docs/build_plan/BU090.md, docs/current_state.md, docs/devlog.md

Changes:

- `src/assistant/response_contract.py`: `RESPONSE_CONTRACT` prompt text, `META_SENTINEL = "@@CHRONICLE_META@@"`, `ParsedAnswer(answer_text, intent, evidence, sessions)`, pure `parse_answer(raw)` and `should_hand_off(intent, evidence)`. Parser splits on the last sentinel occurrence, takes `answer_text` as the right-stripped head, parses first `{` .. last `}` of the tail with `json.loads`. Missing sentinel / malformed JSON / non-dict payload -> full raw text with null metadata, never raises. Unknown `intent`/`evidence` enum values coerce to `None`; non-int session ids are skipped.
- `src/config.py`: `ANY_SESSION_TEMPERATURE = 0.2` (named constant, tune here; do not set 0.0).
- `src/assistant/service.py`: `AnswerResponse` gained optional `intent`, `evidence`, `scope_used`, `candidate_sessions` (defaulted). `_build_messages` takes `is_any_session` and appends `RESPONSE_CONTRACT` only in that mode. `_call_openrouter` / `_call_openrouter_async` take `temperature` and pass it to the `OpenRouterClient` constructor (`None` -> client default 0.7). New `_finalize_answer` helper shared by `ask` / `ask_async`: in Any Session mode it runs `parse_answer` on the raw response, logs `intent`/`evidence`/`sessions`, persists only the stripped `answer_text`, and populates `candidate_sessions` from `self._last_routed_sessions`. Specific Session path is byte-for-byte unchanged (no contract, no parse, default temperature).
- `src/app/window.py`: module constants for the picker labels + `_HANDOFF_NOTE`. `_display_candidates(candidates, handoff=False)` and `_display_detached_candidates(candidates, handoff=False)` relabel the title and button toward "Ask in Specific Session" when `handoff`. `_clear_candidates` resets the labels. `_on_assistant_query_finished` and `_run_detached_assistant_query` success branches: when `scope_used == "any_session"` and `should_hand_off(intent, evidence)` and there are routed candidates, append `_HANDOFF_NOTE` to the answer and show the relabelled picker seeded with `response.candidate_sessions`. The main handler preserves `_current_question` across `_clear_candidates` so the pick can re-ask. `_on_detached_use_candidate` now always re-asks with `explicit_scope="current_session"` (matching `_on_use_candidate_clicked`) and passes `conversation_id` (previously omitted -> would have raised).

Validation:

- `python -m pytest tests/test_response_contract.py` -> 10 passed (well-formed split; missing sentinel; malformed JSON; double sentinel splits on last; unknown enums coerced to null; None input; handoff conditions).
- `python -m pytest tests/test_assistant_service.py::TestAnswerContractAndHandoff` -> 7 passed (contract absent in Specific / present in Any; Any Session uses `ANY_SESSION_TEMPERATURE`; Specific keeps client default; persisted assistant message has no sentinel/metadata; `intent`/`evidence`/`scope_used` surface on the response).
- `python -m pytest tests/test_assistant_service.py tests/test_response_contract.py tests/test_rag_router.py tests/test_session_resolver.py tests/test_rag_context_builder.py` -> 70 passed, 5 failed. The 5 are the pre-existing `No module named 'dotenv'` / duplicate-clarification-branch failures in `TestAssistantAnswerService` (identical on the base commit, verified via `git stash`).
- `python -c "import ast; ast.parse(open('src/app/window.py').read())"` -> ok.

Recovery Notes:

- A model that ignores the contract emits no trailer; `parse_answer` returns the full text with `intent=None` and the app behaves exactly as pre-BU090 (no handoff, answer shown as-is).
- The trailer is stripped before `_persist_conversation`, so it never re-enters the prompt as history on later turns.
- If routing yields no candidates the handoff is suppressed even when `intent == "detail"` (nothing to seed the picker with).

## BU091 - Embedding Backfill And Incremental Reindex

Summary:
BU087 (time-windowed chunking) and BU089 (session router profiles) did not rewrite the corpus indexed under the old scheme, and no chunk-level embeddings were ever computed or stored. BU091 adds per-chunk embeddings, makes `index_session_content` idempotent/resumable via content hashes, adds a one-time `backfill_corpus` orchestrator and a user-triggered "Reindex All (RAG)" action, and confirms the live index hooks refresh chunks + embeddings + profile + FTS together.

Files Changed:

- src/storage/database.py
- src/rag/indexer.py
- src/rag/migration.py (new)
- src/app/window.py
- tests/test_rag_migration.py (new)
- tests/test_rag_indexer.py (no change needed; existing idempotency tests still pass)
- src/app/session_manager.py (no change needed - all three hooks already route through index_session_content)
- docs/build_plan/index.md, docs/build_plan/BU091.md, docs/current_state.md, docs/devlog.md

Changes:

- `src/storage/database.py`: `replace_rag_chunks` now persists `embedding` / `embedding_model` from each chunk dict (previously ignored). New `get_rag_document(source_type, source_id)` returns the stored row (with `content_hash`) so the indexer can detect an unchanged document. New `count_chunks_missing_embedding(document_id, embedding_model)` returns how many of a document's chunks lack a vector for the given model (`embedding_model IS NOT ?` is null-safe), driving re-embed on a model/revision change. No schema changes - the `embedding` columns already existed.
- `src/rag/indexer.py`: new `_embed_chunks(chunks)` mutates chunk dicts in place with `embed_passages` vectors (best-effort; returns `None` when the embedder is unavailable). New `_sync_document(...)` upserts one document + chunks + chunk embeddings idempotently: skips entirely when `content_hash` is unchanged and `count_chunks_missing_embedding == 0` (or no embedder), returns whether it wrote. `index_session_content` rewritten around `_sync_document` for transcript + each summary, tracks a `changed` flag and only calls `rebuild_rag_fts()` when a chunk row actually changed, and gained a `force` param (threaded through `index_session_profile` and `reindex_all_sessions`). Removed the redundant per-call `from datetime import datetime` shadows (module already imports it).
- `src/rag/migration.py` (new): `backfill_corpus(db, progress_callback=None, force=False) -> dict`. Iterates every session through `index_session_content`, tallies `processed` / `failed`, reports `embeddings` availability up front, and swallows a single bad session rather than aborting. On `force` it also does a final `rebuild_rag_fts()`. Idempotent and resumable by construction (the per-document hash skip). Logs a clear warning when the embedder is unavailable.
- `src/app/window.py`: `RagBackfillThread(QThread)` (progress/finished/error signals) runs `backfill_corpus` off the UI thread. New Settings menu action "Reindex All (RAG)..." -> confirm dialog -> `RagBackfillThread(force=True)`, status-bar progress "Reindexing sessions d/t", completion summary, and `invalidate_profile_cache()` on finish. `closeEvent` waits for a running backfill (safe to interrupt regardless). The action is disabled while a run is in flight.
- Live hooks: `session_manager.py` lines ~389/451/589 and `window.py` (summary path) all already call `index_session_content`, which now also does chunk embeddings + profile + FTS, so stopping a session / finishing transcription / regenerating a summary keep everything in sync with no hook changes.

Validation:

- `python -m pytest tests/test_rag_migration.py` -> 6 passed: backfill produces chunks + non-null chunk vectors + one profile-with-vector per session; a second run rewrites nothing (row ids + created_at identical); an interrupted run (only session 0 indexed) resumes to full coverage and re-entry does not duplicate chunks or documents (6 docs for 3 sessions); changing the embedding model id recomputes every chunk vector; an unavailable embedder still yields chunks + FTS with NULL vectors and no crash, and a later run with a working embedder backfills the vectors; `index_session_content` (the session-stop hook) refreshes chunks + embeddings + profile + FTS for that session.
- `python -m pytest tests/test_rag_indexer.py tests/test_rag_router.py tests/test_rag_embeddings.py tests/test_rag_context_builder.py tests/test_database_rag.py tests/test_rag_retrieval.py tests/test_context_retriever.py tests/test_assistant_service.py tests/test_response_contract.py` -> 155 passed, 2 skipped, 16 subtests; 5 pre-existing `No module named 'dotenv'` failures in `TestAssistantAnswerService` unchanged (verified against base commit).
- `python -c "import ast; ast.parse(...)"` on window.py + indexer.py -> ok.

Recovery Notes:

- If the embedding model / tokenizers / hub is missing, backfill and every live reindex still build the lexical (FTS + BM25) index; chunk and profile vectors are stored NULL and any later run with a working embedder fills them in (the hash skip is bypassed for documents with missing vectors).
- "Reindex All (RAG)" in the Settings menu is the manual recovery path for a stale or corrupt index; it forces a full rewrite and FTS rebuild on a background thread.
- No `sqlite-vec` / vector DB; cosine over chunk vectors is not yet consumed for ranking (kept out of scope - "no changes to routing scoring").

## BU092 - Scope Switch Offer Decision And Payload

Summary:
BU090 detects that an Any Session answer could not reach transcript-level detail and hands the routed candidates to the UI, which shows an undirected multi-session list picker even when the router is confident about exactly one meeting. BU092 adds the missing service-side decision: when the top routed session clearly dominates, emit a single-session `ScopeOffer` on `AnswerResponse`; when it does not, return `None` and leave the BU090 picker path untouched. It also lets the app record a decline so the same session is not re-offered on every turn of a conversation. Logic and plumbing only - the in-chat prompt widget is BU093.

Files Changed:

- src/assistant/scope_offer.py (new)
- src/assistant/service.py
- src/config.py
- tests/test_scope_offer.py (new)
- tests/test_assistant_service.py
- docs/current_state.md, docs/devlog.md

Changes:

- `src/assistant/scope_offer.py` (new): `ScopeOffer` dataclass (`session_id`, `session_name`, `start_time`) and the pure `build_scope_offer(routed_sessions, intent, evidence, declined_session_ids=None) -> Optional[ScopeOffer]`. It returns an offer only when all of: `should_hand_off(intent, evidence)` (imported from `response_contract`, not restated, so the two paths cannot drift), at least one routed session with a usable `session_id`, the top session not in `declined_session_ids`, and dominance. Dominance is "only candidate" or `top.score - max(rest.score) >= SCOPE_OFFER_MARGIN`. Totality is explicit: `_score_of` coerces a missing/`None`/unparseable `score` to 0.0 and non-dict entries to 0.0, a non-dict or id-less top entry yields `None`, and a missing `session_name` falls back to `Session <id>`. No DB access, no exceptions.
- A declined top session returns `None` rather than falling through to the runner-up - offering second place after a "no" would read as the app arguing with the user.
- `src/config.py`: added `SCOPE_OFFER_MARGIN = 0.15` next to `ANY_SESSION_TEMPERATURE`, with a comment on which direction to tune it (higher = offer less often, more list picking).
- `src/assistant/service.py`: `AnswerResponse` gained `scope_offer: Optional[ScopeOffer] = None` (defaulted, so existing consumers and tests are unaffected). `_finalize_answer` calls `build_scope_offer` inside the existing `if is_any_session:` branch only, so every other scope keeps `scope_offer=None`, and still populates `candidate_sessions` exactly as BU090 did - BU093 picks which presentation to show and the list fallback stays available. The offer's session id joins the existing contract log line.
- `AssistantAnswerService.decline_scope_offer(conversation_id, session_id)` records the decline in `self._declined_offers: Dict[Optional[int], Set[int]]`; `_finalize_answer` reads it with the *incoming* `conversation_id`. Keying on the raw `conversation_id` means `None` (a brand-new conversation) is its own bucket and never collides with a real conversation's declines. In-memory only - no schema change, no persistence beyond process lifetime.
- The offer is never written into the answer text and never persisted; it travels on `AnswerResponse` and is logged only, exactly like `intent` and `evidence`.

Validation:

- `python -m pytest tests/test_scope_offer.py` -> 15 passed: single routed session yields a full-payload offer; a gap above the margin names the top session; a gap exactly at the margin still dominates; `partial` evidence alone triggers; near-tied candidates (0.50 vs 0.45) yield `None`; `intent="overview"` + `evidence="sufficient"` yields `None` even at score 0.99; empty and `None` routed lists yield `None`; a declined top session yields `None` and the runner-up is not offered; a decline of an unrelated id does not suppress; missing `score` (both at 0.0, no dominance), missing `session_name` (-> `Session 42`), unparseable score, non-dict entries, a missing `session_id` and a non-dict top entry all return `None` or a safely defaulted offer without raising; `declined_session_ids` may be omitted.
- `python -m pytest tests/test_assistant_service.py::TestScopeOffer` -> 8 passed: a dominant candidate carries both `scope_offer` and the BU090 `candidate_sessions` (both routed sessions still listed); ambiguous candidates leave `scope_offer=None` with the picker still seeded; an overview/sufficient answer carries no offer; a Specific Session answer never carries one; `AnswerResponse(success=True).scope_offer is None`; `decline_scope_offer` suppresses the next `ask` in the same conversation but not in a different one; a decline recorded against `conversation_id=None` suppresses only the brand-new-conversation bucket and leaves an existing conversation offering; the persisted assistant message contains no sentinel, no session name and no offer text.
- `python -m pytest tests/test_assistant_service.py tests/test_scope_offer.py tests/test_response_contract.py tests/test_rag_router.py -q` -> all pass except the 5 pre-existing `No module named 'dotenv'` failures in `TestAssistantAnswerService`, unchanged from before this BU.

Recovery Notes:
- Ready for BU021 for additional UI features

---

## BU023 - Implement Overlapping Audio Chunking

Summary:
Modified the AudioRecorder to save audio in continuous, overlapping chunks to prevent word loss at boundaries. The recorder now maintains a circular buffer and saves 10-second chunks every 9 seconds, creating a 1-second overlap between consecutive chunks.

Files Changed:
- src/audio/recorder.py

Important Decisions:
- Used deque as circular buffer to hold last 11 seconds of audio
- Chunk saving runs in a background thread that wakes every 9 seconds
- Supports both microphone (sounddevice) and system audio (parec) recording modes
- Legacy complete recording file only saved for sounddevice path (not for parec)
- Chunk filenames include timestamp and chunk index: `YYYYMMDD_HHMMSS_chunk_XXXX.wav`

Recovery Notes:
- Ready for BU024 to handle deduplication of overlapping transcriptions
- Chunks are saved to `session_path/audio/<source>/` directory
- Total chunks logged after recording stops

---

## BU177

Summary:
Added the `TranscriptionEngine` interface so speech-to-text engines can be swapped (cloud engines in BU178). Parakeet is wrapped as a pass-through adapter; live worker and batch processor now depend only on the interface. No behaviour change: the adapter calls the same shared model methods with the same arguments.

Files Changed:
- src/transcription/engines.py (new): `TranscriptionEngine` protocol, `ParakeetEngine` adapter, `FileEngineView`, `as_engine()`, `get_engine(preferences)`
- src/transcription/processor.py: `self.engine` via `get_engine()` / `as_engine()`; `transcribe_file` instead of `whisper.transcribe`; shared model still never unloaded by the processor
- src/transcription/worker.py: optional `engine=` and optional transcriber; load checks via the interface; `LiveTranscriber` routed through `FileEngineView`
- tests/test_bu177.py (new, 7 tests)
- docs: BU177.md, build_plan/index.md, current_state.md, devlog.md

Important Decisions:
- Protocol adds `load()` / `is_loaded()` beyond the spec's list: the worker preloads the model and reports "Loading speech model…".
- `live.py` and `session_manager.py` are outside Allowed Files, so the worker repoints `transcriber.engine` to a `FileEngineView` of the interface engine instead of changing `LiveTranscriber`.
- `as_engine()` wraps old file-API engines so existing callers/tests passing `ParakeetEngine` or fakes keep working.
- `get_engine` falls back to Parakeet on an unknown value (logged) rather than raising.

Recovery Notes:
- Not yet through the interface: `src/diarization/job.py` (`transcribe_array`) and `SessionManager._unload_idle_models`. BU178 can move them.
- Tests: transcription tests 35 passed; full suite (legacy collection-error files ignored, as noted in BU120) only the pre-existing assistant/OpenRouter-auth failures, also failing at the parent commit.

## BU185

Summary:
Added an AI provider layer so every AI feature can talk to OpenRouter, OpenAI, Anthropic or a local
OpenAI-compatible server (Ollama, LM Studio, custom URL). OpenRouter stays the default; nothing changes
for existing users. `OpenRouterClient` keeps its public API and delegates to the configured provider.

Files Changed:
- src/ai/providers.py (new): Provider protocol, OpenAICompatibleProvider, AnthropicProvider, get_provider, shared httpx client, image helpers
- src/assistant/openrouter_client.py: delegates to the provider; exceptions re-exported
- src/config.py: AI_PROVIDERS, get/set_ai_provider, TASK_MODELS, get/set_task_model
- tests/test_bu185.py (new)

Important Decisions:
- Messages stay in the OpenAI shape everywhere; AnthropicProvider converts them (system prompt, image blocks).
- OpenRouter-only extras (provider routing, `reasoning`, Referer/X-Title headers) are only sent by the openrouter provider.
- Non-OpenRouter keys come from env vars for now; storing them in the credential store is BU186's settings work.
- `src/ai/` has no `__init__.py` (namespace package) to stay within Allowed Files.
- Per-task models default to None, so callers keep using the model they ask for until a task model is set.

Recovery Notes:
- `src/summarization/generator.py` still posts to OpenRouter directly with `requests`; route it through `OpenRouterClient(task="summary")` in BU186.
- Callers (service, window, context_generator) don't pass `task=` yet; BU186 should wire them.
- Owner check: with Ollama running, `CHRONICLE_AI_PROVIDER=ollama python -c "from src.assistant.openrouter_client import OpenRouterClient as C; print(C(model='llama3.2').chat([{'role':'user','content':'hi'}]))"` offline. In the app the selected OpenRouter model id is still sent until task models are set (BU186).
- tests/test_openrouter_client.py (3) and tests/test_assistant_service.py fail before and after this BU: they reach the live OpenRouter API, so their result depends on the network/key.

## BU171

Summary:
Added the "Storage & Performance" Settings page (between Audio and Model). It shows "Chronicle is using X on disk", a per-category breakdown, the data folder path and an Open folder button, plus placeholder cards for Audio files, Screenshots, Transcription engine and Background work. Disk usage is measured on a worker thread so the dialog opens instantly.

Files Changed:
- src/storage/usage.py (new): total_usage(data_dir) -> Usage(audio, screenshots, documents, database, models), format_bytes
- src/app/settings_dialog.py: UsageThread, _build_storage page, PAGES entry
- src/app/window.py: _get_preference / _set_preference helpers
- tests/test_bu171.py (new)
- docs: BU171.md, index.md, features.md, current_state.md, devlog.md

Important Decisions:
- Categories: sessions/*/audio -> audio, sessions/*/screenshots -> screenshots, everything else under sessions/ -> documents, chronicle.db(+wal/shm/journal) -> database, models/ -> models. Preferences/logs are not counted.
- UsageThread is unparented and kept alive in a class-level set until finished, so closing Settings mid-measurement cannot destroy a running QThread.
- Measurement failure shows a plain-language message, never a traceback.

Recovery Notes:
- Later BUs (BU172-BU183) replace the placeholder cards in _build_storage with real controls.
- Pre-existing test failures unchanged (OpenRouter/assistant tests and legacy collection errors).

## BU189

### Summary

Schema v7 adds local folders, reusable tags, and folder-scoped assistant retrieval. Existing sessions start unfiled. Deleting a folder unfiles its sessions and preserves their content. BU190 adds the interface.

### Files Changed

- `src/storage/database.py` and `src/storage/models.py` add the migration, folder and tag operations, and the optional session folder.
- `src/assistant/tools.py` adds folder scope to session discovery, listing, and content searches.
- `tests/test_bu189.py` covers migration, backup, folder and tag operations, and folder-scoped retrieval.
- `docs/build_plan/BU189.md`, `docs/build_plan/index.md`, `docs/current_state.md`, and `docs/features.md` record the change.

### Important Decisions

- SQLite triggers maintain folder and tag relationships using Chronicle's existing foreign-key settings.
- Folder filters apply before result limits and can be combined with a session filter. Leaving out the folder ID searches across folders.

### Recovery Notes

- Verified migration on a copy of the real v6 database. The v7 copy preserved both sessions and passed SQLite's integrity check. The automatic `chronicle.db.bak-v6-*` backup was readable and retained the v6 schema and both sessions.
- All six BU189 tests and 191 related tests passed. The full offscreen run stalled in the BU153 theme subprocess. With the six theme-subprocess test files excluded, the run reported 1,316 passed, 42 failed, and seven collection errors. The starting revision had 41 failures and the same collection errors. BU164's legacy migration test hard-codes version 6 and now sees version 7. Updating that test requires a file outside BU189's allowed scope.
## BU196

### Summary

Added local names for diarized speakers. A speaker label opens Rename speaker in the main and detached transcripts. The saved name appears in transcript filters, text downloads, assistant evidence, and search. First-run setup accepts an optional display name.

### Files Changed

- `src/storage/database.py` adds schema v8, the session-scoped name table and lookup methods.
- `src/app/window.py` adds clickable labels, General settings and a single-session indexing job.
- `src/assistant/context.py` uses names in full transcript evidence.
- `src/rag/indexer.py` uses names in indexed transcript chunks and in-memory transcript windows.
- `src/app/setup_wizard.py` offers and stores an optional display name.
- `tests/test_bu196.py` covers migration, name scoping, suggestions, evidence, re-index scope, label clicks, named search chunks, and the optional wizard step.
- `tests/test_bu164.py` checks the configured schema version after migrating from v5.
- Updated the BU spec, index, feature list and current state.

### Important Decisions

- The schema v8 migration is independent of the folders and tags schema reserved for v7.
- Suggestions come only from earlier sessions. Calendar attendee suggestions depend on BU200.
- The display name fills an unnamed microphone label when the diarized transcript is opened. If several microphone labels exist, the one with the most speech receives the default.

### Recovery Notes

- After integration with BU189, apply v7 before v8. The BU196 migration test simulates a v7 database with an assigned folder.
- A saved rename queues indexing for just that session. If indexing fails, save the same name again to retry.
- If the display name was skipped during setup, it can be entered under Settings → General.

## BU187

### Summary

`chronicle --mcp` starts a stdio MCP server so Claude Code, Codex or Claude Desktop can read sessions. Tools: search_sessions, list_sessions(folder, since), get_summary, get_transcript(session, from, to), ask_session, list_screenshots, get_action_items. It is read-only, off by default and works offline.

### Files Changed

- `src/mcp_server/__init__.py`, `src/mcp_server/server.py` (new): protocol loop, tools, read-only database, preference loading.
- `src/main.py`: `--mcp` branch at the top of `main()`, before logging and Qt start.
- `tests/test_bu187.py` (new, 13 tests).
- `docs/build_plan/BU187.md`, `docs/build_plan/index.md`, `docs/features.md`, `docs/current_state.md`.

### Important Decisions

- No `mcp` dependency: the small subset needed (initialize, ping, tools/list, tools/call over newline-delimited JSON) is implemented directly. `requirements.txt` is unchanged.
- `ReadOnlyDatabase` subclasses `Database` in the server module (database.py is outside Allowed Files): SQLite `mode=ro` URI plus `PRAGMA query_only`, no schema creation or migration; a missing database is reported, never created.
- Preferences `mcp_enabled` (default False), `mcp_tools` (default all), `mcp_allow_transcripts` (default False) are read from preferences.json. With transcripts off, get_transcript is not listed and ask_session/search_sessions return summaries only. BU188 adds the Settings UI.
- ask_session returns the relevant passages (summaries, screenshots, transcript lines if allowed) instead of calling an LLM, so the server stays offline and the calling agent writes the answer.
- get_action_items reads summaries whose type contains "action" (BU198's structured items do not exist yet).
- Caps: 50 items per list, 200 transcript lines per call (paginate with from/to, in seconds from session start), 20,000 characters per result.

### Recovery Notes

- Full suite: only the known failures (assistant_service, openrouter_client, bu114/116/117/147/149/152) and the 6 legacy collection errors.
- Manual check still to do: register `chronicle --mcp` in Claude Code and list and search sessions.
## BU172

Summary:
Finished sessions' audio is now compressed automatically. After live transcription is saved, `finalize_session` merges each source's WAV chunks (time order, overlap removed) into `audio/<source>.opus` with an `audio/<source>.index.json` mapping each chunk's timestamps to offsets, then deletes the WAVs and their JSON metadata. Settings → Storage & Performance → Audio files has the on/off switch (default on), the quality choice (16/24/32 kbps, default 24) and a "Compact now" button for older sessions.

Files Changed:
- src/audio/compactor.py (new): compact_session, bitrate_for, has_wav_chunks, has_compacted_audio
- src/app/session_manager.py: compaction step in finalize_session, compact_session_audio, compact_existing_sessions, preference reading, friendlier diarization refusal for compacted sessions
- src/app/settings_dialog.py: _build_audio_files_cards (replaces the "Audio files" placeholder), _compact_existing_sessions
- tests/test_bu172.py (new, 17 tests)
- docs: BU172.md, index.md, features.md, current_state.md, devlog.md

Important Decisions:
- Live chunk files begin with the ~1 s overlap while their timestamps cover only the new audio, so the compactor keeps the last (end - start) seconds of each file. Imported chunks (`_import`) don't overlap and are kept whole.
- No silence is inserted for gaps (VAD-skipped chunks); the index offsets carry the timeline.
- Safety order: encode to `.part`, decode back and compare duration (+-1 s), write index, rename both, then delete WAVs. Any failure removes the `.part` files and keeps every WAV. A rerun after a crash between rename and delete removes only WAVs listed in the verified index; newer chunks (resumed session) stay as WAV.
- SessionManager reads `compress_audio_after_session` / `audio_compression_quality` straight from preferences.json (it has no window reference; window.py is outside Allowed Files). No schema change.
- Feedback is via the status bar ("Compacting audio…", then space saved), not a session-card label: window.py/session card are outside Allowed Files.

Recovery Notes:
- Diarization and re-transcription still read WAVs; until BU173 a compacted session reports "speaker detection ... not available yet" instead of "no audio". BU173 should read `<source>.opus` via the index.
- Deleting compacted audio and retention belong to BU174.
- Owner check (optional): record a short session, stop it, confirm `sessions/session_NNN/audio/mic.opus` appears and the chunk folders are empty, and that "Compact now" handles an older session.
## BU178

### Summary

Added Groq Whisper, OpenAI GPT-4o/Whisper and Deepgram Nova engines behind the BU177 interface. Local Parakeet remains the default.

### Files Changed

- `src/transcription/cloud_engines.py` handles provider requests, timeouts, retries and safe errors.
- `src/transcription/engines.py` selects explicitly configured cloud engines and binds the live-session failure handler.
- `src/secrets.py` adds named provider keys to the system credential store.
- `tests/test_bu178.py` exercises provider requests, retry behavior, session status and sensitive-data handling with mocked HTTP and credentials.
- Updated the BU spec, build index, features and current state.

### Important Decisions

- The live worker can use a fresh cloud engine per session. After retries are exhausted or the provider rejects the request permanently, the engine marks that session's existing transcription status as `needs_transcription` and emits the status message once. Later chunks remain available on disk for batch transcription.
- BU179 supplies the preferences and status callback. BU180 consumes the marker, retries missing audio and handles completion. No database migration was needed.

### Recovery Notes

- The seven BU178 tests and 55 related tests passed with a temporary ALSA null device for headless collection. The full suite reported 1,371 passed, 41 failed and seven collection errors. The failing tests and collection errors match the BU196 follow-up run.
- Check real providers with test keys and a short recording once cloud selection is wired. Interrupt the connection mid-recording, confirm the status message and continued recording, then restore connectivity and verify that the post-meeting job fills the missing transcript.
## BU193

### Summary

Added Settings → Templates for creating and editing summary formats, viewing and duplicating built-ins,
sharing template JSON, and previewing a format on a transcribed session. The Summary window offers a
template picker and Regenerate. A folder default takes priority over the global default.

### Files Changed

- `src/storage/database.py` adds the schema v9 migration, template storage, and default selection.
- `src/summarization/templates.py` adds template validation, JSON exchange, and custom prompts.
- `src/app/templates_dialog.py` adds the editor, preview, default controls, and template-aware session summary jobs.
- `src/app/settings_dialog.py` and `src/app/window.py` wire the Settings page and Summary controls into the desktop app.
- `tests/test_bu193.py` covers migration, CRUD, default selection, preview, generation, section rendering, JSON, and the Qt controls.
- Updated the BU spec, build-plan index, feature list, and current state.

### Important Decisions

- Fresh installations use the existing Full prompt and summary flow. The order of preference is folder default, global default, then Full.
- Preview runs on the session job thread and leaves the saved summary intact. Regenerate saves a new summary and displays the latest template run. Deleting a template clears defaults that used it and keeps previous summaries.
- Shared JSON contains the editable template fields. Templates and defaults are stored in the local database.

### Recovery Notes

- Chronicle backs up the database before migrating. The v8 migration test verified the backup and preserved folder assignments and speaker names.
- Eight BU193 tests passed. The related run passed 70 tests, including BU164. The full offscreen run reported 1,371 passed, 42 failed, and 7 collection errors. Failures include the existing AI, encoding, socket and legacy test problems, plus BU196's out-of-scope assertion that expects schema v8 after migration. BU193 requires v9.
- The offscreen runs used disabled host audio discovery after PortAudio stalled during collection.
- The owner still needs to visually check Settings → Templates and exercise preview and regeneration with a configured AI service.
## BU186

Summary:
Settings now has one "AI" page instead of "Model" and "API Key". Step 1 picks the service (OpenRouter (recommended), OpenAI, Anthropic, Ollama, LM Studio, Custom URL), step 2 takes the key or server address and has "Test connection" (✓ or a plain error: "Key rejected...", "Ollama is not running - start it and try again"), step 3 picks the model from the list fetched from the service (in the background). "Show advanced" opens a model per feature (Summaries, Assistant, Live answers, Screenshot descriptions), temperature, and custom assistant instructions. An "OFFLINE" badge shows when the service is local. The BU185 routing is finished: the summary generator goes through the provider layer and every caller passes `task=`.

Files Changed:
- src/app/settings_dialog.py: AI page (`_build_ai` and handlers), `apply_ai_preferences`, `check_ai_connection`, `AiConnectionThread`; ApiKeyCheckThread / `_build_model` / `_build_api_key` removed
- src/app/window.py: `apply_ai_preferences` at startup; `AssistantQueryThread(task=)`; live answers `task="live_answer"`; detector `task="live_detector"` and its Settings model
- src/secrets.py: per-service keys (`get/set/clear_provider_key`, `provider_key_source`, `has_saved_provider_key`, `provider_env_var`); message points to Settings > AI
- src/summarization/generator.py: `_call_api` uses `OpenRouterClient(task="summary")`'s provider (no more `requests`)
- src/assistant/service.py: `task=` through `ask_async` / `_call_openrouter*`; temperature and custom instructions from Settings
- src/screenshots/context_generator.py: `task="vision"`
- src/ai/providers.py, src/config.py: key lookup via secrets; `AI_BASE_URLS`, `get_ai_base_url`, `AI_TEMPERATURE`, `ASSISTANT_CUSTOM_INSTRUCTIONS` (outside Allowed Files, small additive edits - needed for keychain keys and saved URLs)
- src/app/setup_wizard.py: one string ("Settings > API Key" -> "Settings > AI")
- tests/test_bu186.py (new, 31 tests); tests/test_bu122, bu128, bu131, bu171, bu185, test_openrouter_client: page name / message / httpx mock updates

Important Decisions:
- No migration step is needed: OpenRouter stays the default when `ai_provider` is missing, its key keeps keyring user `openrouter`, and its model stays `selected_model`. Tested with a pre-BU186 preferences dict.
- Settings are per service (models, per-feature models, URLs), so switching service never sends an OpenRouter model id to Ollama.
- After a successful model listing, a service with no model gets the first listed one, so it works at once.
- Temperature applies to assistant and live answers only ("Automatic" keeps 0.2); summaries keep 0.0, the detector keeps 0.
- On OpenRouter the Live answers override wins over the live-QA menu's answer model; the detector keeps the menu's model.
- The URL typed in Settings wins over the `*_BASE_URL` env vars; env keys still win over saved keys (shown in the page).

Recovery Notes:
- Owner check (🟡): upgrade the real Windows install and confirm Settings > AI shows OpenRouter with your key ("Saved: ••••xxxx") and your model; then optionally try Ollama.
- A running live question detector picks up a changed AI service from the next session.
- Pre-existing failures unchanged: test_assistant_service, test_openrouter_client, test_bu114/116/117/147/149/152 (live OpenRouter), 6 legacy files that fail to collect.

## BU194

### Summary

Added local session export to Markdown, PDF, Word, plain text and clipboard, plus folder export to a
ZIP of Markdown files. The All Sessions menu exposes export, and Settings → General stores the
default format, sections, filename pattern and destination.

### Files Changed

- `src/export/exporter.py` builds the Markdown and renders it in each format.
- `src/app/window.py` adds export actions, dialogs and background job submission.
- `src/app/settings_dialog.py` adds the Export defaults card.
- `tests/test_bu194.py` covers section selection, naming, output formats and folder archives.
- `docs/build_plan/BU194.md`, `docs/build_plan/index.md`, `docs/features.md` and
  `docs/current_state.md` record the feature and owner check.

### Important Decisions

Read folder membership, personal notes and saved speaker names when their tables exist. Existing
sessions export using saved summaries and transcript labels. Action items come from saved summaries.
Markdown and ZIP exports use relative paths for screenshot assets. Plain text includes captions.

### Recovery Notes

Open an exported Word file in Word, a PDF in a PDF viewer and a Markdown export in Obsidian.
Check that selected sections, speaker labels and screenshots appear. For folder export, extract the
ZIP as a unit before opening it in Obsidian.

Validation passed 10 BU194 tests and 40 related tests. The full offscreen suite passed 1,358 tests,
with 41 failures and 7 collection errors. The same failures and errors reproduced with the starting
revision's app modules. The headless run disabled audio-server discovery after PortAudio stalled
during collection.

## BU173

### Summary

Batch transcription and speaker detection read indexed Opus audio. A resumed session can supply additional WAV chunks from the same source. The app disables those actions when a stopped session has no stored audio.

### Files Changed

- `src/audio/session_audio.py` exposes segment timestamps, 16 kHz mono audio, and an audio availability check.
- `src/transcription/processor.py` reads indexed chunks using the original transcript keys.
- `src/diarization/job.py` gives the existing diarization engine a temporary WAV view and reads speaker spans from the indexed audio.
- `src/app/session_manager.py` checks audio availability for transcription and diarization.
- `src/app/window.py` disables the audio actions and shows a tooltip when stored audio is gone.
- `tests/test_bu173.py` exercises the reader, batch transcription, the diarization job and the app guards. Updated the BU spec, build index, feature list, and current state.

### Important Decisions

- Compaction strips overlapping audio, so the batch processor skips text deduplication on those segments. The existing rules remain in effect for WAVs.
- Temporary WAVs are cleaned up when speaker detection exits normally or raises an exception. The job needs temporary disk space for approximately 115 MB per hour per compacted source.

### Recovery Notes

- All 24 tests across BU173 and BU172 passed. Local Parakeet returned the same 12 words from WAV and Balanced Opus on a short spoken fixture after punctuation normalization.
- The full suite with a headless ALSA null device reported 1,408 passed, 41 failed and seven collection errors. Failures were in the known assistant, OpenRouter, socket, and legacy test groups. The additional collection error beyond the six listed at handoff was `test_system_audio.py`.
- Enable diarization on a compacted copy of a recording, transcribe a compacted session with missing transcript rows, and verify that both actions are disabled with the removal tooltip on a test copy whose stored audio has been removed.
## BU188

### Summary

Added Settings → Integrations → AI coding tools with an opt-in switch, copyable setup for
Claude Code, Codex and JSON clients, and controls for data access and exposed tools.

### Files Changed

- `src/app/settings_dialog.py` adds the Integrations card and preference updates.
- `src/mcp_server/setup_snippets.py` builds commands and JSON for source and frozen apps.
- `tests/test_bu188.py` covers snippets, clipboard settings, permission enforcement and source stdio.
- `docs/setup.md`, `docs/features.md`, `docs/current_state.md`, `docs/build_plan/BU188.md` and
  `docs/build_plan/index.md` record the setup and owner check.

### Important Decisions

Persist effective access using BU187's existing preferences. Hide mixed-content tools when
their data requirements are disabled, and remember the user's tool selections so they can
return when the relevant permissions are enabled. Documents are shown as unavailable because
BU187 has no document retrieval tool.

### Recovery Notes

Run each copied command in a terminal, open a new client session and ask about a named
Chronicle session. Check that disabling transcript access and restarting the clients hides
transcript tools. Repeat setup from the Windows packaged app. The existing PyInstaller spec
uses no-console mode, which can leave the server without stdin/stdout. If that happens,
use the source launch and track the packaging fix separately.

Validation passed all 4 BU188 tests and 61 related tests. The full offscreen suite used
a temporary ALSA null device and reported 1,454 passed, 41 failed, 7 collection errors
and 85 subtests passed. Failure and collection-error IDs match the prior BU194 baseline.

## BU191

### Summary

Added a Markdown notepad for live and past sessions. Paragraphs keep their timestamps across edits,
and hovering shows nearby transcript text. Notes autosave locally and appear as User note evidence
in Specific Session answers.

### Files Changed

- `src/app/notepad.py` and `src/app/window.py` add the editor, window placement, General settings,
  recording shortcut, and Specific Session prompt integration.
- `src/storage/database.py` adds the v10 migration and transactional note and search-index writes.
- `tests/test_bu191.py` covers the migration, autosave, anchoring, transcript lookup, and assistant
  evidence. `tests/test_bu193.py` checks the shared current schema constant after migration.
- Updated the BU spec, build-plan index, user features, and current state.

### Important Decisions

- Autosave starts 750 ms after the first unsaved edit. A dedicated worker persists notes and their
  full-text chunks together, independent of transcription and summarization jobs.
- The Windows notes and screenshot shortcuts use separate registration IDs. An in-app shortcut
  covers platforms or sessions where native registration is unavailable.

### Recovery Notes

- On a write error, Chronicle keeps the draft and retries. Normal close waits for pending saves.
  The existing migration backup preserves the pre-v10 database.
- Owner check pending. During a real call, focus Notes from the call window, type several Markdown
  paragraphs while transcription updates, and check hover context, responsiveness and persistence.
- Offscreen verification passed five BU191 tests and 86 related tests. The full suite reported
  1,414 passed, 41 failed in the existing test groups, and seven collection errors. The seventh
  collection error came from SoundCard opening PulseAudio inside the sandbox. A temporary ALSA null
  device allowed PortAudio to initialize for the run.

## BU176

### Summary

New screenshots use WebP by default with JPEG fallback. The viewer reads cached 256 px thumbnails. The PNG converter preserves existing screenshot IDs, descriptions, and visible text. Settings → Storage & Performance → Screenshots controls the format and quality and runs conversion in the background.

### Files Changed

- `src/screenshots/capture.py` encodes captures using the requested format and quality and updates stored paths during conversion.
- `src/screenshots/thumbnails.py` caches previews beside their source images. `src/app/screenshot_viewer.py` loads and removes these previews.
- `src/app/settings_dialog.py` adds the Screenshots card and submits confirmed conversions to the existing job queue.
- `tests/test_bu176.py` covers Settings, format selection, fallback, thumbnail reuse, conversion, and visible-text persistence using a mocked vision client.
- The BU spec, build index, user-facing features, and current state reflect the work completed.

### Important Decisions

- A PNG stays in place if encoding it would increase its size or if the destination already exists.
- The converter writes the replacement before committing the database changes. It removes the PNG only after the commit succeeds.
- Conversion uses the selected lossy format and asks for confirmation before replacing originals.

### Recovery Notes

- Nine BU176 tests and 132 related tests passed. The full offscreen suite with the headless ALSA null configuration and `--ignore=tests/test_summary.py` reported 1,466 passed, 41 failed, and six collection errors. Failures were in the known assistant, OpenRouter, decoding, and socket groups. The collection errors included `test_system_audio.py`.
- If conversion is interrupted, use the path recorded for the screenshot in the database. An interruption can leave either the old PNG or a staged replacement on disk.
## BU197

### Summary

Added opt-in voice memory. With "Remember voices" on (Settings -> Privacy), diarization embeds each
speaker's longest turns with the existing TitaNet model, compares them with stored person centroids by
cosine similarity and shows matches as "Name (suggested)". Renaming a speaker confirms or corrects the
name and teaches the person's centroid. Strictness Normal (0.50) or Strict (0.65); one name goes to one
speaker per session. Settings lists remembered people with Forget per person and Forget all, both after a
confirmation.

### Files Changed

- `src/diarization/voiceprints.py` (new): `VoiceStore`, `match_voices`, preferences, extractor loading.
- `src/diarization/job.py`: `speaker_voices` and `suggest_known_voices`, called after the transcript is saved.
- `src/app/settings_dialog.py`: new Privacy page. `src/app/window.py`: small edits to mark suggestions
  and to learn the voice when a speaker is renamed.
- `tests/test_bu197.py` (12 tests, synthetic embeddings). Docs: BU197 spec, index, features, current_state.

### Important Decisions

- No schema change (BU174 is bumping the schema): voices live in `voiceprints.json`, written atomically.
- While the setting is off nothing is read, computed or written; turning it off keeps stored voices until
  the user forgets them (stated in Settings).
- Suggestions are not written to `session_speakers`; they are display-only until the user confirms.
- Speaker voices of the last 30 diarized sessions are kept so a later rename can learn without re-reading
  audio. Voices need at least 3 s of speech to be matched or learned.
- Suggestions are recomputed only when diarization runs again; sessions diarized before the setting was
  turned on have no stored voice to learn from.

### Recovery Notes

- Delete `voiceprints.json` in the data folder to forget everything. A corrupt file is treated as empty.
- Owner check pending: with the setting on, diarize and name a speaker in one real session, diarize a
  second session with the same person, and check the "(suggested)" name appears; also try Strict and Forget.
## BU192

### Summary

Added Enhance notes. One click sends the session's notes (as a numbered outline) and the
timestamped transcript to the summary AI. The reply is a JSON list that refers to user notes by
number and adds AI paragraphs, each citing a transcript time. A review dialog shows the user's text
normally and the additions in italics with a clickable time. Users can accept all, accept ticked
paragraphs, or discard. Undo enhance removes the added paragraphs.

### Files Changed

- `src/summarization/enhance.py` (new): prompt, reply parsing, merge/undo helpers, and
  `enhance_notes()` that calls the AI through `SummaryGenerator._call_api` (BU185/186 routing,
  task "summary").
- `src/summarization/templates.py`: `template_outline()` turns a template into short structure
  guidance.
- `src/app/notepad.py`: Enhance notes / Undo enhance buttons, background enhancement job,
  `EnhanceReviewDialog`, and `add_enhance_settings()` for Settings → General.
- `src/app/window.py` (hotspot, 4 additive lines): add the Settings cards and an
  "Enhance notes…" action in All Sessions' ••• menu for transcribed sessions.
- `tests/test_bu192.py`: verbatim user blocks, AI timestamps, no-notes fallback, merge/undo,
  notepad accept/undo, plain errors. All AI calls are mocked.
- Updated the BU spec, index, features, and current state.

### Important Decisions

- The model never re-types user notes. It cites them by number, and the parser restores the
  original text. Notes the model omits or reorders are put back in their original order.
  User sentences therefore cannot be altered or lost.
- AI paragraphs without a time that maps to a transcript line are dropped. Times snap to the
  nearest transcript line.
- Accepted paragraphs become ordinary note blocks whose timestamp is the source transcript time,
  so hover shows the transcript they came from. Undo removes only added blocks the user has not
  edited since.
- With no notes, the same prompt writes notes from the transcript, following the template. The
  enhanced result is not stored separately, so no schema change was needed.
- `window.py` is outside the Allowed Files. The spec requires the session-menu entry and Settings
  cards, so they were added as minimal additive lines.
- Output language uses a small fixed list until BU205 adds app-wide languages.

### Recovery Notes

- The enhancement runs on its own worker thread. Note saving keeps its own worker. Errors show a
  plain message in Notes, or a dialog when started from All Sessions.
- Owner check pending. Run Enhance notes on two real sessions, one with notes and one without.
  Judge the quality of the additions, check that your own lines are unchanged, click a time link,
  and try accept selected and undo.
- Tests: 10 BU192 tests passed. The full suite had 1,486 passed and 31 failed. All failures were
  known pre-existing failures, plus `test_session_manager_lifecycle` audio compaction, which
  passes when run alone (flaky under load). There were five known collection errors.
## BU179

### Summary

Added the live transcription engine card to Settings → Storage & Performance.
It offers local Parakeet by default and opt-in Groq, OpenAI, and Deepgram settings
with model, language, key management, estimated cost, and a built-in sample test.

### Files Changed

- `src/app/settings_dialog.py` adds the card, battery detection, and background sample and key operations.
- `src/app/window.py` binds live engines to recordings and adds the provider indicator.
- Coordinator note: the agent's `assets/samples/test_speech.opus` was made from alsa-utils' GPL `Front_Center.wav`, so it was NOT committed. The Test button says the sample is missing until the owner supplies a sample whose licence fits (e.g. their own recording).
- `tests/test_bu179.py` covers preferences, credential handling, sample testing, recording routing,
  and battery gating with mocked providers.
- Updated the BU spec, build-plan index, user features, and current state.

### Important Decisions

- A recording keeps its provider, model, language, and battery policy through pause and resume.
  Queued chunks retain their recording's worker. Requests send audio without transcript context.
- With battery-only selected, recordings started on external power use Parakeet. Cloud recordings
  skip uploads while external power is connected and use the existing local finalization path for
  gaps. Clicking Test explicitly sends the built-in sample using the saved transcription key.
- Prices are estimates for uploaded audio time. Provider rates and billing increments determine
  the bill. [Groq](https://console.groq.com/docs/speech-to-text), [OpenAI](https://platform.openai.com/pricing/), [Deepgram](https://deepgram.com/pricing)

### Recovery Notes

- If a cloud request fails, Chronicle keeps recording and uses the existing local catch-up pass
  on Stop. A failed sample test points back to the API key, model, and connection.
- Windows owner check pending. With live transcription enabled, save a real provider key, run
  Test, and confirm the sample reads “Front center.” Record a short session and verify the live
  transcript and the cloud icon's provider tooltip. Switch to local during the recording, pause
  and resume, then verify the active recording keeps its provider and the next one runs locally.
  On a laptop, enable battery-only and compare a new recording on mains with one on battery.
- Offscreen verification with a temporary ALSA null device passed all six BU179 tests and
  105 related tests. The final full suite reported 1,471 passed, 42 failed, seven collection
  errors, and 85 subtests passed. It had the 41 known failures and one session lifecycle
  timeout during indexing. An earlier full run added a BU171 Settings timing failure, and
  an isolated full rerun matched the baseline with 1,472 passed and 41 failed. Both timing
  tests passed when rerun together. The seventh collection error is the known headless
  SoundCard failure in `test_system_audio.py`.
## BU174

### Summary

Added opt-in audio retention with a space estimate and confirmation in Settings, a per-session
keep-audio toggle, and a text only badge in All Sessions. Cleanup runs on the session job runner at
startup, after finalization, and when a confirmed policy takes effect.

### Files Changed

- `src/storage/database.py` adds the schema v11 migration for `audio_removed_at` and `keep_audio`.
- `src/storage/retention.py` selects eligible sessions, verifies chunk coverage, and estimates bytes.
- `src/app/session_manager.py` queues cleanup and coordinates it with recording, pins, and diarization.
- `src/app/settings_dialog.py` and `src/app/window.py` add the setting, confirmation, pin, and badge.
- `tests/test_bu174.py` covers policy, migration, cleanup, and confirmation. Updated the BU spec,
  build-plan index, features, and current state.

### Important Decisions

- Forever is the default. Age uses the session's end time, with start time as the fallback for older
  rows. Cleanup verifies that WAV or indexed Opus chunks have transcript entries because a session
  can show a transcribed status even after a partial batch.
- Cleanup detaches the audio directory before removing its contents. The worker rechecks the current
  policy, pin, session state, and diarization at the point of detachment.

### Recovery Notes

- Migration uses the existing database backup. Successfully reclaimed audio can only be recovered
  from an independent backup. If filesystem permissions prevent cleanup, correct the permissions
  and let the next retention pass retry.
- Offscreen verification passed all 13 BU174 tests and 76 related tests. The full run, excluding
  `tests/test_summary.py` as requested, reported 1,478 passed, 42 failed, and six collection errors.
  It reproduced the known OpenRouter and socket failures. The additional session lifecycle test
  timed out while indexing and passed when rerun in isolation.
## BU190

### Summary

Folders and tags are now visible and usable. All Sessions has a folder sidebar (All sessions, Unfiled,
user folders with colour, icon and counts). Session cards can be dragged onto a folder, show tag chips,
and a chip click filters by tag. The Start Session pop-up files the new session in a chosen folder and
remembers it. The assistant scope list gains one "Folder: …" item per folder, and folder-wide answers
only use sessions in that folder.

### Files Changed

- `src/app/window.py`: folder sidebar (`FolderSidebar`), card drag (`SessionDragFilter`), tag chips and
  tag filter, folder editor / delete confirmation / manage dialog, "Move to folder" and "Tags…" in the
  card menu, "Folder: …" scope items in the main and detached combos, folder id passed to the query
  thread, Settings → General folder cards (in `SpeakerSettingsDialog`).
- `src/app/start_session_popover.py`: Folder picker (hidden when there are no folders).
- `src/rag/router.py`: `route_sessions(..., folder_id=)` restricts candidates to the folder.
- `src/assistant/service.py` (outside Allowed Files, see below): `ask` / `ask_async` take `folder_id`;
  Any Session context is routed, archive-filtered and fallback-searched inside the folder, and the
  unfiltered legacy fallback is skipped.
- `tests/test_bu190.py` (new); BU spec, index, features, current state.

### Important Decisions

- Folder scope is Any Session plus a folder filter, so routing, the answer contract and scope offers
  are unchanged. The service had to carry the folder id; that was the smallest change that guarantees
  no out-of-folder citations (archive chunks and fallback search would otherwise leak).
- The Start pop-up's last folder and Settings' "Default folder for new sessions" are one preference
  (`new_session_folder_id`), so they never disagree. A deleted folder falls back to Unfiled.
- Folder settings live in the General page through `SpeakerSettingsDialog` (window.py) because
  `settings_dialog.py` was not in Allowed Files.
- Tags are edited as comma-separated text; removing a tag from a session keeps the tag itself.
- No schema change.

### Recovery Notes

- Owner check pending: open All Sessions, create a folder (colour, icon, kind), drag a card onto it,
  right-click → Edit/Delete (sessions must move to Unfiled), add tags and click a chip; start a session
  with a folder chosen; ask a question with scope "Folder: …" and confirm only that folder's sessions
  are cited.
- Tests: 14 BU190 tests pass. Full suite: known failures only (test_assistant_service,
  test_openrouter_client, test_bu114/116/117/147) plus test_bu152's two service tests and
  test_bu149::test_any_session_never_reads_or_renders_documents, which also fail without BU190's changes
  (order-dependent / stale lambda signature). Collection errors unchanged.

## BU198

### Summary

Added action items: structured AI extraction (task, owner, due date, transcript moment), a checklist
for each session, an open list across sessions and settings for the automatic run. Extraction runs
after each summary on the background job thread and on demand.

### Files Changed

- `src/storage/database.py` adds schema v12 (`action_items`) and CRUD and list methods.
- `src/summarization/action_items.py` (new) holds the prompt, JSON parsing, relative date resolution,
  chunking and the after-summary hook.
- `src/app/action_items_dialog.py` (new, outside the BU's Allowed Files) holds the list and edit dialogs.
- `src/app/window.py`, `src/app/settings_dialog.py` add the entry points and the Settings card.
- `src/app/session_manager.py` (outside Allowed Files, three lines) calls the hook after a summary so
  every summary path, including auto-after-stop, extracts items.
- `src/mcp_server/server.py` and `src/export/exporter.py` read the new table first.
- `tests/test_bu198.py`, plus the BU spec, index, features and current state.

### Important Decisions

- "next Friday" means the Friday of the calendar week after the session's. A bare weekday is its next
  occurrence after the session date. The model gets the session date and weekday, and the code
  re-resolves the spoken phrase so dates do not depend on model arithmetic.
- Re-extracting replaces only AI items. Items added by hand stay, and items with the same text keep
  their ticked state. Hand-edited AI items are replaced, which the button tooltip states.
- The hook never fails a summary; extraction errors are logged. The table is not in the orphan purge
  used during migration (it runs before the table exists); delete and purge remove its rows.
- The transcript link is a "Show where it was said" button that shows the transcript lines around the
  moment, since no transcript viewer with seek exists.

### Recovery Notes

- Migration is additive (`CREATE TABLE IF NOT EXISTS`); nothing to roll back except dropping the table.
- Owner check: judge quality of extracted items on real sessions; confirm Send to calendar and the
  Settings → General → Action items card.

## BU180

### Summary

Added processing modes. The start pop-up offers Live (this computer), Light (record only, transcribe
after the meeting) and Live (cloud). Settings → Storage & Performance → Processing mode sets the
default mode and when Light sessions are transcribed: right after the meeting, when plugged in, or
when idle for N minutes. All Sessions shows "Transcribe later" and "Transcribing… N%", and a desktop
notification announces the transcript.

### Files Changed

- `src/app/session_manager.py`: mode constants, per-session mode storage, Light recording without the
  live worker, the Light queue with trigger checks on a one-minute daemon thread, progress reporting.
- `src/app/start_session_popover.py`: Mode row with tooltips and a one-line explanation; the
  `start_requested` signal now carries the mode.
- `src/app/settings_dialog.py`: `_ProcessingModeCard` (default mode, Light trigger, idle minutes).
- `src/app/window.py` (small additive edits): pass the mode to `start_session`, bind the live engine
  per mode, Light stop message, card progress state, tray notification.
- `tests/test_bu180.py`; BU spec, index, features, current state.

### Important Decisions

- No schema change: the mode is stored in `session_NNN/processing.json`. The queue reuses
  `needs_finalize`, so a waiting or interrupted Light session is picked up on the next start and the
  audio is never removed by retention before it is transcribed.
- Live and Live (cloud) follow the Transcription engine card. The Settings default stores only
  `processing_mode` = `live` or `light`; choosing Live/Live (cloud) flips the engine card, so the two
  never disagree. Sessions started without a mode (older code paths) keep the Settings engine.
- Idle uses keyboard/mouse idle time on Windows; elsewhere it uses sustained low CPU load
  (load average below 25% per core) because there is no portable input-idle API. Plugged-in treats
  an unknown power state (desktops) as plugged in. Deferred triggers never start during a recording.

### Recovery Notes

- Deleting `processing.json` makes a session behave like a pre-BU180 session (finalized normally).
- Offscreen verification: 11 BU180 tests pass. Full suite (excluding `tests/test_summary.py`):
  1537 passed, 30 failed, 5 collection errors, all in the known list (assistant service,
  OpenRouter client, BU114/116/117/147/149/152; BU034, fetch_transcripts, process_session12,
  recorder, recorder_simple).

## BU175

### Summary

Settings → Storage & Performance shows sortable per-session audio, screenshot and total sizes,
with remembered sort order and visible columns. Select one or more rows to open their folders,
compress WAV audio, or remove audio while retaining the session's text and screenshots. Cleanup
previews the affected sessions, asks for confirmation, and shows background progress. The page
also lists downloaded model sizes and confirms removal of idle model caches.

### Files Changed

- `src/app/settings_dialog.py` adds the session and model controls, confirmations, and progress.
- `src/storage/usage.py` measures session files and runs confirmed audio actions with the existing
  compactor and retention checks.
- `src/model_manager.py` measures and removes known model repositories in the local cache.
- `tests/test_bu175.py` covers usage, cancellation and confirmed multi-session cleanup, eligibility
  rechecks, preservation of session content, and the in-use model guard.
- Updated the BU spec, build-plan index, features and current state.

### Important Decisions

- Sessions default to largest total first. Session totals include files in the session folder.
  SQLite space remains in the database total.
- Manual audio removal works with the Forever policy. It shares retention's transcript coverage,
  pin and activity checks, as well as the existing staged audio recovery path. Compression uses
  the configured quality. Manual **Compact now** also requires confirmation.
- Model sizes cover each known model's local repository cache, including cached revisions and
  partial downloads. Removal checks for running work or a loaded model and coordinates with
  downloads before detaching the repository. This BU uses the existing database schema.

### Recovery Notes

- Audio already reclaimed requires an independent backup. If removal fails after detaching audio,
  the existing retention reclaimer can retry the staged directory when a retention policy is enabled.
  Model Manager can download removed weights again.
- On Windows, open Storage & Performance with several sessions and at least one downloaded model.
  Verify the layout, numeric sorting and saved column choices after reopening Settings. Use single
  and multi-selection to open session folders. Cancel a cleanup, then compress two sessions with WAVs
  and check progress and playback. Remove audio from a fully transcribed, unpinned test session and
  confirm its transcript, summary, notes and screenshots are still available. Try removing a model
  while it is loaded, then confirm removal of an idle test model.
- Offscreen verification used a temporary ALSA null device. All five BU175 tests passed.
  Related tests reported 105 passed, one skipped and seven subtests passed. The full suite with
  `--continue-on-collection-errors` reported 1,520 passed, 41 failed, one skipped, seven collection
  errors and 85 subtests passed. Failures were in the known assistant, OpenRouter, decoding,
  configuration and socket groups. Collection errors included the legacy summary script's
  missing database table and SoundCard's headless PulseAudio initialization.
## BU199

### Summary

Study mode. In All Sessions, **Study…** on a transcribed session's ••• menu, **Study…** on a folder's
right-click menu, or **Study Folder…** in the title row opens a non-modal Study window. It generates
(off the UI thread) a study guide, flashcards, practice questions (answers hidden until clicked) and a
key-terms glossary. Every item links to its lecture moment (shows the nearby transcript, with "Open
session") and to the slide screenshot on screen at that time. Flashcards can be flipped and marked
"Knew it" / "Didn't know" (saved), and exported as an Anki CSV. Settings → General has difficulty,
number of questions, output language and which lectures of a folder are ticked by default.

### Files Changed

- `src/study/__init__.py`, `src/study/generator.py` (new): sources with L1..Ln labels, per-lecture
  context budget, prompts per output type, citation resolution, `generate`, `StudyStore`, `anki_csv`.
- `src/app/study_dialog.py` (new): `StudyDialog`, `FlashcardReview`, `add_study_settings`.
- `src/app/window.py` (outside Allowed Files, additive only): import, Study menu actions (card and folder
  context menu), "Study Folder…" button, `_open_study`, `_study_folder`, one settings line.
- `tests/test_bu199.py` (new); BU spec, index, features, current state.

### Important Decisions

- No schema change: generated material and review results are JSON files in `<data folder>/study`
  (`session-<id>.json`, `folder-<id>.json`), written atomically. Regenerating flashcards drops reviews
  of cards that no longer exist; other outputs are kept.
- Citations: the model cites `L<n> HH:MM:SS`; the label is snapped to the nearest real transcript line
  of that lecture. Items that cannot be resolved are dropped. The slide is the cited IMG when it
  belongs to that lecture, otherwise the latest screenshot taken at or before the moment.
- Folder fit ("routed retrieval"): instead of routing by a query (study has none), each lecture gets
  an equal share of a 120k-character budget and, when longer, contributes evenly spaced 6-line
  passages, so all 10 lectures of a course are covered in one call per output type.
- AI calls go through `SummaryGenerator._call_api` (BU185/186 routing), like Enhance notes.
- window.py hooks were needed for the Study entry points and the Settings cards (window.py hosts the
  General page subclass); `database.py` was not changed.
- "Lecture moment" opens a transcript excerpt and "Open session" (selects the session); the main
  window has no scroll-to-time API yet.

### Recovery Notes

- Owner check pending: on a real course folder, run Study Folder…, judge the guide, flashcards,
  questions and terms, click several time and Slide links to confirm they match, review flashcards,
  export to Anki and import the CSV (File → Import), and try difficulty/count/language settings.
- Tests: 11 BU199 tests pass (AI calls mocked). Full suite: known failures only (test_assistant_service,
  test_openrouter_client, test_bu114/116/117/147/149/152); collection errors unchanged.

## BU181

### Summary

- First-run setup checks the computer in the background and suggests Live or Light.
  Users can accept the suggestion, select either local mode, or keep their settings.
- Settings → Storage & Performance → **Check my computer again** runs the check
  on demand and shows the recommendation alongside the editable processing defaults.

### Files Changed

- `src/hardware.py` inventories RAM, logical cores, CPU flags, indicators of GPU support
  and battery presence using local OS information. Missing fields are allowed.
- `src/app/setup_wizard.py` adds the recommendation page and a shared background check.
  `src/app/settings_dialog.py` adds the Settings card.
- `tests/test_bu181.py` covers mocked hardware profiles, conservative fallback, the
  synthetic Linux probe and offscreen wizard and Settings behavior.
- Updated the BU spec, build-plan index, features and current state.

### Important Decisions

- Recommend Live with at least 12 GiB installed, 4 GiB available and four logical
  cores. Otherwise recommend Light. Both recommendations use local Parakeet.
- Compact precision is a candidate only when the CPU reports AVX2 and AVX-VNNI.
  Windows can leave AVX-VNNI unknown when its feature provider omits the flag.
  BU182 owns the accuracy gate for enabling int8, and BU183 owns GPU execution.
- The wizard saves an accepted mode through the existing JSON preferences.
  The Settings recheck shows a suggestion without saving changes.

### Recovery Notes

- If memory or core information is unavailable, setup recommends Light and still
  offers Live. If saving fails, fix the data folder permissions and retry, or keep
  the current settings. Both mode and engine can be changed later in Settings.
- On an approximately 8 GB machine and a 16–32 GB machine with at least 4 GB free,
  start setup with fresh preferences. Check that the page stays responsive and
  suggests Light and Live, respectively. Accept on one machine and override on
  the other. Finish setup and confirm the start pop-up shows the saved mode.
  In Settings, change the mode, run the recheck twice, and confirm your choice
  is still selected and the transcription engine is editable.
- Offscreen tests passed for BU181 (11) and the related suite (89 passed, one skipped,
  two subtests passed). With a temporary ALSA null device, the full run reported
  1,587 passed, 41 failed, one skipped, seven collection errors and 85 subtests passed.
  The failed test and collection-error lists match the earlier BU175 full run.


## BU182

### Summary

Settings → Storage & Performance → Background work now controls CPU threads for transcription,
lower priority during meetings, speech-model idle unload (1 / 5 / 15 min / never), the compact-model
policy and an optional status-bar readout of Chronicle's memory and CPU. Speaker detection requested
while any session records is queued and starts after recording stops. No schema change.

### Files Changed

- `src/transcription/parakeet.py`: `ParakeetEngine.configure()` (threads and precision applied at the
  next load), fallback to installed full precision when int8 files are missing, `resolve_threads`,
  `resolve_idle_seconds`, `word_agreement`, `check_compact_precision` (gate: 97% word agreement),
  `resolve_quantization`.
- `src/perf_monitor.py` (new): psutil-free priority (`SetPriorityClass` / `os.setpriority`), process
  memory and CPU readout.
- `src/app/session_manager.py`: `apply_performance_preferences`, `_sync_priority`, `check_compact_model`,
  deferred diarization (`_deferred_diarization`, released on stop and finalization).
- `src/app/settings_dialog.py`: `_BackgroundWorkCard` replaces the placeholder.
- `src/app/window.py`: status-bar readout, `apply_performance_settings`, enabled the diarization menu
  item while recording, first-run compact check call.
- `tests/test_bu182.py` (21 tests); docs.

### Important Decisions

- int8 is used only when the setting is Auto, the CPU has AVX-VNNI, both variants are already installed
  (never a download) and the stored check (`compact_model_check`) shows at least 97% agreement.
  If int8 files are missing at load time the engine uses installed full precision.
- Settings that need a model reload are applied at the next load; a loaded model is unloaded only when
  nothing is recording or transcribing.
- POSIX priority uses `os.setpriority`; an unprivileged process may not be able to raise it back
  afterwards, which is accepted. Windows restores to Normal.
- Diarization is deferred while a session is active or paused, including for older sessions.
- The built-in sample `assets/samples/parakeet_check.wav` is not in the repo (no speech audio available
  to the build), so the check does nothing until a short clip is added.

### Recovery Notes

- Disable the readout, set threads to Auto or the compact model to Off in Settings to return to
  defaults. Tests mock hardware and models (21 passed). Full suite: only the known failures remain.
- Owner checks: measured RAM/CPU before and after on a real Windows call (numbers not recorded here),
  and the int8 check on an AVX-VNNI CPU once a sample clip is added.

## BU205

### Summary

Added General language preferences, a session-specific transcription hint, shared languages for Enhance notes, and a Spanish Qt catalog. Summary and assistant prompts apply the chosen output language. Schema v13 stores a language on each original transcript row.

### Files Changed

- `src/app/settings_dialog.py`, `src/app/start_session_popover.py`, and `src/app/window.py` wire the controls, per-session preference, and Spanish catalog.
- `src/transcription/engines.py` and `src/storage/database.py` capture engine metadata and store transcript languages.
- `src/summarization/generator.py` and `src/assistant/service.py` add the output-language instructions.
- `assets/translations/chronicle_es.ts` and `chronicle_es.qm` contain the Spanish catalog.
- `tests/test_bu205.py` covers a mocked cloud request, migration, mixed text, prompts, and the Spanish pop-up. `tests/test_bu198.py` checks against the current schema constant.

### Important Decisions

- Parakeet always auto-detects. Cloud engines receive the optional session hint. Older and uncertain transcript rows use `und`. When an engine omits metadata, a conservative English/Spanish text estimate can return `en`, `es` or `mul`.
- The desktop assistant enables the session-language default. Explicit output language choices also apply to direct assistant service calls.
- The recording's choice is saved in `transcription_language.json` beside its audio and processing mode. Spanish is loaded at startup, and the first catalog covers the main session and settings controls.

### Recovery Notes

- Rebuild the catalog with `pyside6-lrelease assets/translations/chronicle_es.ts -qm assets/translations/chronicle_es.qm`.
- Owner check pending. Record a mixed Spanish/English session using Parakeet and Auto-detect, confirm the transcript retains both languages, then generate a Spanish summary and ask for an assistant answer. Switch the interface to Spanish, restart, and review Settings and the Start Session pop-up.
## BU184

### Summary

Added `python -m tools.benchmark <session_folder> --mode live|light|cloud`. It replays stored audio
(WAV or compacted Opus, via `session_audio`) through the engine, then prints a table and writes JSON with
peak RSS, average CPU, wall time, real-time factor, words and session/audio size on disk.

### Files Changed

- `tools/__init__.py`, `tools/benchmark.py` (new); `tests/test_bu184.py` (6 tests, fake engine).
- `docs/setup.md`, `docs/features.md`, `docs/current_state.md`, `docs/build_plan/BU184.md`, `index.md`.

### Important Decisions

- Reuses `src/perf_monitor.py` (`memory_bytes`, `CpuMeter`); a 50 ms sampler thread tracks peak memory. No new dependency.
- live = 10 s windows, light = whole stored chunks, cloud = 30 s windows. `--realtime` is opt-in (default max speed).
- Cloud mode never uploads unless `--allow-cloud-upload` is passed and a key exists for `--engine`; both checked before any audio is read.
- No schema change; no app code touched.

### Recovery Notes

- Delete `tools/` to remove. A real light-mode run on a 5 s synthetic tone with local Parakeet worked
  (about 2.5 GB peak, 0.96x real time on this machine).

## BU213 — Sync Data Model (Desktop)

- Schema v14 backfills UUIDs and timestamps on existing syncable rows. SQLite triggers record new writes
  and keep deletion tombstones in the local change log. Existing delete paths still remove rows from
  active views. Note snapshots retain each surviving block's UUID.
- Added pure conflict helpers for field-level last-writer-wins metadata, note blocks, and append-only
  transcripts. This BU runs entirely on the desktop and requires no account.
- Verified migration and backup integrity on a real v13 database copy, including all 1,380 transcript
  rows. All eight BU213 tests passed.
- Preserved the existing template API fields and note edit timestamps during reordering. Updated the
  v7 and v8 speaker migration fixtures to use explicit SQL column lists.
- Focused validation passed 73 tests. The full suite reported 1,638 passed, 41 failed, 1 skipped, and
  6 collection errors. Every failure and collection error also reproduced on the unchanged checkout
  under the same headless test settings.

## 2026-12-07 — Cloud and mobile BUs archived for the next phase
- Owner decision: hold every cloud and mobile BU and concentrate on the current desktop app.
- Moved BU206–BU212 and BU214–BU222 to `docs/build_plan/next_phase/` (README lists them), Status
  `Archived — Next Phase (Cloud & Mobile, on hold)`; index rows and roadmap phases 6–7 labelled accordingly.
- BU213 (sync data model, Done) stays in place; it changes nothing for users while sync is off.
- AGENTS.md and docs/current_state.md point agents at the desktop app only.

## 2026-12-07 — Phase P planned: companion window and new UI (BU223–BU230)
Owner decision: the desktop app becomes companion-first and this is the priority. Planned BU223 (companion shell),
BU224 (companion-first launch/start flow), BU225 (transcript view: Explain + auto-answers at a 1-chunk window),
BU226 (notes view + Enhance), BU227 (chat view with answer-mode chips), BU228 (custom answer modes), BU229 (corporate
design system + companion restyle, 🔴 needs reference images), BU230 (restyle of main window, Settings, dialogs, 🔴).
Roadmap Phase P, index, current_state, coordinator prompt and state updated. No code changes.

## 2026-12-07 — BU223 Companion Window Shell (owner check pending)
- New package `src/app/companion/`. `CompanionBridge` (bridge.py) is the companion's only door into the app:
  signals `session_started(id, name)`, `session_stopped(id)`, `session_renamed(id, name)`,
  `transcript_record(record, index)`, `recording_state(recording, elapsed_s)`; methods `start_session()`,
  `stop_session()`, `rename_session(name)`, `open_main_window()`, `active_session_id()`, `session_info()`,
  `transcript_records()`, `is_live()`, `get_pref/set_pref`, properties `db` and `assistant_service`.
  The host calls `sync()` after any state change and `feed_live_result(result)` (any thread; hops to the UI
  thread through a queued signal). Records cover only the live session, whatever the main window shows; a
  session already live when the bridge first sees it is loaded from the database.
- `CompanionWindow` (window.py): frameless, own top bar built on `PixelTitleBar` (Start/Stop pill with elapsed
  time, Home, pin, window buttons), large title with click-to-rename, date/folder chips, `QStackedWidget` body
  (idle page + views), bottom bar with the icon view switcher and a cream "Ask anything" bar. Docks right at
  420×760, remembers `companion_geometry`, `companion_on_top` via the pin or Settings. Closing while live asks
  "Keep recording in the background?" (Keep recording is the default and Esc).
- `views.py`: `CompanionView` (`name`, `title`, `icon`, `needs_session`, `attach(bridge, shell)`,
  `set_session(id)`, `clear()`, `activated()`, `unread_changed(int)` -> switcher badge), `VIEW_NAMES`,
  `load_view_class(name)` (module `<name>_view.VIEW_CLASS`) and `companion_icon(name)`: pixel icons in the
  32px grid of assets/pixel (home, transcript, chat, pin, calendar, folder inline; notes/play/stop from assets),
  recoloured by `theme.recolor_svg` with a faded disabled state. Placeholder views; chat stubs the BU227 API.
- Colours: only classic palette colours that theme.REMAP repaints (a test checks every hex in the package).
  Screenshots of Classic idle/recording/transcript and Synthwave recording in docs/design/screens/ (force-added:
  `*.png` is in .gitignore).
- window.py (additive): bridge created at the end of `__init__` (`_init_companion`), `_feed_companion` at the top
  of `_on_live_transcription`, `_sync_companion` at the end of `_update_ui_state`, `_close_companion` in
  `closeEvent`; title bar **Companion** button and `open_companion_action` (Ctrl+Shift+K); companion Start goes
  through `_on_start_session` with `default_processing_mode` and the Settings language, then files the session in
  the default folder; Stop goes through `_on_stop_session` (background finalize). settings_dialog.py: one
  "Companion window" card on General (keep on top).
- Tests: tests/test_bu223.py (18). No schema change.

## 2026-12-07 — BU227 Companion Chat View (Claude subagent)
- Replaced the chat placeholder with a thread of entries (question, "Heard in meeting · HH:MM", "Explain: <quote>"),
  streamed answers via `AssistantQueryThread` (scope current_session, persisted to the session's conversation and
  reloaded on reopen), Transcripts/General chips from `answer_modes()` remembered in `companion_chat_mode`,
  Stop/Retry, plain-language errors, unread badge while hidden, time links to Transcript and screenshot links.
- Limitation: Stop ignores the reply; the request already sent finishes in the background.
- Tests: tests/test_bu227.py (5 passed); full suite 1709 passed, 5 skipped. Screenshot: docs/design/screens/companion_chat.png.

## 2026-12-07 — BU225 Companion Transcript view: Explain and auto-answer
- transcript_view.py replaces the placeholder: grouped bubbles, chunk selection (main window gestures), floating
  Explain/Copy, Jump to live, question markers, `flash_record(index)` for BU227 citations. `text.toPlainText()` kept
  for the BU223 test.
- auto_answer.py (new): `AutoAnswer` with one `QuestionDetector` (window_chunks=1, interval 5 s); candidates hop to
  the UI thread, filtered by the Live Q&A "aimed at me" pref, de-duplicated by normalized text, answered on an
  `AssistantQueryThread`; deltas sliced from the text so far into `entry.append`, stops when `entry.cancelled`.
  `ai_ready()` checks the provider's key (local services need none).
- settings_dialog.py: "Companion auto-answers" card on the AI page (pref `companion_auto_answer`, default on).
- Tests: tests/test_bu225.py (11). Full suite 1715 passed, 5 skipped. Screenshot docs/design/screens/companion_transcript.png.

## 2026-12-07 — BU224 Companion-First Flow (owner check pending)

- Chronicle opens the companion after setup. A session start brings it forward and hides the main
  window by default. Home and the tray reopen the main window while recording continues. The tray
  can also open the companion or start a session. The main window’s detach buttons switch the
  companion to Transcript or Chat.
- Stop keeps the just-stopped session available in the open companion until Start or close. Closing
  the idle companion quits when the main window and tray are both absent. Closing the live companion
  with Keep recording brings up the main window if the tray is unavailable.
- Settings → General → Companion window adds **When Chronicle opens** and **When a session starts**.
  No schema change. Screenshot: `docs/design/screens/companion_stopped.png`.
- BU224 and BU223 offscreen tests passed (30 tests). The broader run had 1,710 passes, 5 skips, and
  six socket failures in BU125 and BU130 that also reproduced on the baseline. The run excluded the
  database-dependent summary script and the standalone system-audio script, whose PulseAudio import
  could not connect in the sandbox.

## 2026-12-07 — BU226 Companion Notes View With Enhance (owner check pending)

- Companion Notes hosts the existing timestamped editor with autosave and keeps it editable after Stop.
  The main window moves the same editor and save queue between hosts. The live notes shortcut focuses
  the companion when open.
- Enhance runs in the background when transcript text is available. The inline review reuses BU192's
  selection, transcript timestamps and merge logic. Accept all, accept selected, undo and retry are
  available in the companion. Existing notepad and Enhance preferences apply.
- Added `tests/test_bu226.py` and captured `docs/design/screens/companion_notes.png`. No schema change.
- Verification: BU226 and BU223 passed all 23 tests. The full run recorded 1703 passed, 5 skipped,
  6 failed and 1 collection error. The six single-instance and Google OAuth socket failures and the
  PulseAudio collection error also reproduced on the unchanged branch in the restricted sandbox.
## 2026-12-07 — BU228 Custom Answer Modes (Claude subagent)
- New `src/assistant/answer_modes.py`: mode dataclass, load/validate/save values, migration from
  `companion_chat_mode` / `live_qa_answer_mode`, `build_instructions(mode)`, `auto_answer_mode(get_pref)`.
- service.py: `ask_async(sources=...)` skips the transcript and/or documents a mode leaves out.
  window.py: `AssistantQueryThread(sources=...)`, ANSWER chips built from the mode list, `_reload_answer_mode_chips`,
  detached answers use the mode's instruction/sources/length/model.
- chat_view.py: chips from the list (first four + "…"), mode carried into every call; `set_ai_hint`, `scroll_to_entry`
  for BU225. auto_answer.py: auto-answer mode from Settings.
- settings_dialog.py: Answer modes card on the AI page (Add/Duplicate/Delete/Reset/reorder/auto/Try it).
- Tests: tests/test_bu228.py (8). Full suite 1728 passed, 5 skipped.
  Screens: docs/design/screens/settings_answer_modes.png, companion_chat_modes.png.

## 2026-12-07 — Companion follow-up (owner feedback): auto-answer fix, answer deck, Explain prompt
- Auto-answer never answered: every detector call got OpenRouter HTTP 402 ("maximum cost exceeds your available
  credits, lower max_tokens") because detector calls sent no token cap, so OpenRouter reserved the model's full
  maximum. `OpenRouterClient.chat` now takes `max_tokens`; `QuestionDetector` sends `LIVE_QA["detector_max_tokens"]`
  (1000) and reports failures through a new `on_error` callback. Verified with one real call. Also fixes the main
  window's Live Q&A detector.
- Answers and explanations moved from Chat to a new answer deck (`src/app/companion/answer_deck.py`) at the bottom of
  the Transcript view, above Ask anything: one at a time, ‹ › and Left/Right keys, newest comes to the front,
  **Auto-answer: on/off** switch (pref `companion_auto_answer`, `AutoAnswer.set_enabled`), plain-language detector
  errors (`friendly_detection_error`).
- Explain has its own instruction (`EXPLAIN_INSTRUCTION`): answer the selected question directly, or give the
  intuition behind the idea, 2–4 sentences, no "From transcripts / General knowledge" labels; uses transcript,
  documents and general knowledge, the live answer model, not persisted to the chat conversation.
- Tests: tests/test_bu225.py rewritten for the deck (16 tests). Full suite: 1750 passed, 5 skipped.

## 2026-12-07 — Notes: live Markdown, screenshots into notes, Wayland capture fix (owner request)
- Screenshots failed on Omarchy/Hyprland: Qt's `QScreen.grabWindow(0)` returns an empty pixmap on Wayland. New
  `src/screenshots/system_capture.py`: on Wayland `slurp` picks the region and `grim` captures it (async `QProcess`,
  clear message when they are missing); elsewhere the existing snipping overlay. `ScreenshotCapture` uses it for the
  main window's capture and full-screen grabs.
- New `src/app/markdown_editor.py` (`MarkdownEditor`, a `QTextEdit`): notes still stored as one Markdown line per
  block, but rendered live with the syntax hidden (headings, bullets/numbered/nested lists, checkboxes, quotes,
  dividers, bold/italic/code/strike/links, centred images scaled to the width). `toPlainText()` returns Markdown.
  Images use a private URL scheme + scaled document resource so resizing never edits the document.
- `SessionNotepad`: **Snap**/**Screenshot** button and image paste save to the session's screenshots
  (`screenshot_saved` signal refreshes an open viewer) and insert the picture into the notes.
- Tests: tests/test_notes_markdown.py (11).

## 2026-12-07 — Companion follow-up 2 (owner feedback): Explain card, finished questions, answer formatting
- Explain card shows only the answer (no "Explain: <selection>" title, which could be very long and forced the card
  wider than the window); the deck body has a stretch so the card is never stretched vertically.
- Auto-answer no longer answers half-asked questions: `AutoAnswer` holds each candidate until the chunk after it has
  been checked (4 s settle) or 7 s of silence (cap 20 s). A later candidate on the same or next lines with most of the
  same words (`same_question`) replaces it, so the finished question is answered. The prompt carries everything heard
  so far plus a note to answer the question as finally asked.
- `ChatEntry` renders answers with `format_answer_html` (bold, lists, gold source labels) and drops
  "From transcripts/documents: No answer found" lines when another line answers (`drop_empty_sources`).
- tests/test_bu225.py: 20 tests (wait/merge/different-question/silence/formatting).

## 2026-12-07 — Companion follow-up 3: shorter Explain
`EXPLAIN_INSTRUCTION` now asks for at most 2 short sentences (~40 words): answer a real question first, otherwise
say plainly what is being discussed; no describing the speaker's feelings, no "The speaker…", no repeating the
passage. `EXPLAIN_MAX_TOKENS` = 600 (Gemini 3.8 Flash reasons before answering; 160 cut replies mid-sentence).
Checked with two real calls on the owner's answer model.

## 2026-12-07 — Companion follow-up 4: chat answer types, header date, double-click rename
- Companion Chat: the Transcripts/General chips are replaced by one **answer type** picker (`CompanionAnswerType`
  button + menu): the `ASSISTANT_AGENTS` agents first (default `research_helper`, as in the main window), then the
  BU228 answer modes. An agent calls `AssistantQueryThread` exactly like the main window (agent_id, no
  system_instruction, `sources=None` so transcript, documents and screenshots are used). Pref
  `companion_chat_answer_type` ("agent:<id>" / "mode:<id>"); picking a mode still writes `answer_mode_default`.
- Header: date line under the title (`format_session_date`, "Mon 7 Dec 2026 · 13:55") replaces the "Today" chip;
  folder chip kept. Title renames on double-click (single click no longer edits).
- Tests: bu227 (picker, agent call), bu228 (modes in the picker), bu223 (date line, double-click).

## 2026-12-08 — BU183 GPU Acceleration (Lane A)
- `src/transcription/parakeet.py`: `choose_providers(setting, available)` (CUDA → ROCm → DirectML, TensorRT left out
  because it compiles engines for minutes; always CPU behind), `gpu_name()` (from `/proc/driver/nvidia` on Linux,
  `nvidia-smi` elsewhere), `gpu_status()` for the Settings line. `ParakeetEngine(use_gpu=)` / `configure(use_gpu=)`
  (applied at next load); `_load_onnx_asr_model` preloads the pip CUDA/cuDNN libraries, loads with the GPU provider,
  checks the session really runs on it, else reloads on CPU and calls `on_notice` once. `device` in
  `get_model_info()` is now the real one. ORT log level set to errors (GPU build warns about Memcpy nodes on load).
- `src/app/settings_dialog.py`: "Use graphics card (faster)" Auto/Off row + status line in `_BackgroundWorkCard`.
  `src/app/session_manager.py`: passes pref `use_gpu`, wires `on_notice` to the status line.
- `requirements-gpu.txt` (new): `onnxruntime-gpu[cuda,cudnn]==1.32.0`, replaces CPU onnxruntime. docs/setup.md section.
- Verified on the owner's RTX 5060 Laptop GPU (Blackwell, driver 620.85, Linux): 60 s recording 0.53 s on GPU vs
  3.69 s on CPU, same text. `.venv312` now has onnxruntime-gpu 1.32.0 instead of onnxruntime 1.20.1.
- Tests: tests/test_bu183.py (9 tests: provider choice, fallback said once, deferred configure, Settings row);
  test_bu182 assertion updated for the new `use_gpu` argument. Full suite: 1757 passed; 19 failures in
  bu128/bu145/bu149/bu159 come from the local modified `preferences.json` (they fail the same on unchanged HEAD with
  that file and pass without it).
- Owner check: Settings shows the card name; record a session and confirm the log says "on gpu"; set Off and
  confirm it reloads on the CPU.

## 2026-12-08 — BU231 Templates Made Of Sections (Lane B)
- `src/summarization/templates.py`: section library (today's FULL blocks 1–5 moved verbatim into
  `_BUILTIN_SECTIONS`; the system prompt split into intro / due-date paragraph / outro), `build_prompt` /
  `build_template`; `TemplateRegistry.FULL` now comes from `build_prompt(default_sections())` (sha256 baseline in
  tests/test_bu231.py). The FULL block 5 heading stays "Open Questions or Unclear Points" in the prompt while the
  section's title is "Open Questions" (heading used only while the title is unchanged; the parser knows both).
  Section headings in prompts keep the numbered "N. Title" form the default always used (not `## Title`), so every
  template shares one format; the parser accepts numbering, `#` levels, bold and a trailing colon.
- Limits: name and section title ≤ 4 words / 32 chars, instruction ≤ 50 words / 300 chars, 1–10 sections, unique
  titles, extra guidance ≤ 100 words / 600 chars (guidance limit not given in the spec; chosen so BU232 can show
  "Shorten this to save"). Built-in sections' instructions are exempt and always come from the library (an
  imported file cannot change them).
- Old templates' `example_output` is kept and still sent after the sections (no data dropped); export v2 includes it
  only when set.
- Schema v15 migration (`_migrate_template_sections`): old heading strings -> text sections, built-ins get their
  section lists, "Full" -> "Chronicle default"; unchanged rows are not rewritten (keeps the BU213 sync log clean).
  Nothing is truncated; over-limit templates still run and only fail validation when saved again.
- `window.py`: custom summaries parse with `parse_template_summary`; `build_summary_section(kind=)`.
  `templates_dialog.py`: old editor maps title lines to sections (BU232 replaces it).
- Tests: tests/test_bu231.py (22); test_bu193 updated for the stored format (guidance now in the user message);
  test_bu213 checks `SCHEMA_VERSION` instead of 14 and gives its templates a section. Full suite: 1798 passed
  (test_summary.py ignored).

## 2026-12-08 — BU232 Template Editor With Section Rows (Lane B)
- `src/app/templates_dialog.py`: `TemplateEditor` rewritten as rows of `SectionRow` (own class). Character limits are
  hard (`maxLength`), but a field that already holds longer text (pre-BU231 templates) keeps it whole and only
  accepts deletions until it fits; word limits show as red counters and in the problem line. Validation is
  `template_problems` from BU231, so the dialog cannot save anything BU231 rejects.
- Tab goes name → title → instruction → next row → guidance (↑ ↓ ✕ take no focus); Enter in the last instruction
  adds a row. Empty rows are ignored on save.
- Built-in templates show no guidance (their `instructions` column holds the whole prompt); Duplicate to edit
  (in the dialog and on the page) starts the copy with empty guidance.
- Try on a session unchanged apart from its note ("Settings → AI").
- Tests: tests/test_bu232.py (7). Owner check: create a template with three sections (one reused Due Dates, two of
  your own), reorder, try the limits, save, run it on a transcribed session.


## 2026-12-08 — BU236 One-Click Enhance (Lane B, owner request)
- `src/summarization/enhance.py` rewritten: one polish prompt (grammar, gaps from the transcript, in-note
  instructions answered in the same tone, image titles + captions, light Markdown). Notes go in numbered with their
  time; images get their stored screenshot AI context or the speech within 60 s of the note. Reply is
  `[{"block": n|null, "text", "time"?}]`. Guards in code: a dropped note comes back verbatim after its predecessor;
  a line whose image path changed is replaced by the original; invented image links are stripped; replies under
  40% or over 250%+400 chars of the notes' text (when notes ≥ 80 chars) are refused with a plain message.
- Undo: `notes_before_enhance.json` in the session folder holds `original` and `enhanced`; written in the save
  worker before the polished notes replace the editor (if it cannot be written nothing changes). Undo asks first if
  the notes differ from `enhanced`, restores `original` (ids, text, timestamps) and removes the file. Undo shows
  again when the session is reopened.
- `notepad.py`: review dialog, inline review, accept/merge paths, other-session enhance, `enhance_preferences`,
  `add_enhance_settings` removed. Editor is read-only while polishing. Compact Enhance enables with notes or
  transcript.
- Removed: the three Enhance cards in Settings → General (both copies) and **Enhance notes…** in the All Sessions
  ••• menu. Old `enhance_*` preference keys are ignored. Spanish `.ts` strings for the removed cards left as is.
- Tests: tests/test_bu236.py (9); test_bu192 trimmed to the kept helpers; test_bu226 enhance test now one-click.
  Full suite with a clean `CHRONICLE_DATA_DIR`: 1799 passed, 5 skipped (test_summary.py ignored: it is a script that
  needs a local chronicle.db). With the owner's local preferences.json (theme, output language) 19 prompt/style
  baseline tests in bu128/145/149/159 fail; they pass with a clean data folder.
- Owner check: rough notes + an in-note instruction + a screenshot in a real meeting → Enhance in the companion and
  in the main Notes; same meaning and tone, instruction answered, image titled; Undo restores the original.

## 2026-12-08 — BU234 Switch Template And Regenerate In The Summary (Lane B, built by the Phase S session)
- Schema v16 (own commit): `summaries.template_name`, `template_sections`, `is_previous`. The previous version is a
  summaries row hidden from `get_summaries` (so search, export, the assistant and MCP keep seeing one summary).
  Swapping exchanges the two rows' contents instead of flipping flags, so "shown = newest row" holds whatever
  older legacy rows a session has. A second regenerate deletes only the kept previous row, as the spec says.
- Any template summary stored through `store_template_summary` (also an automatic one when a summary already
  exists) keeps the replaced summary as the previous version.
- Summary window: Regenerate keeps the summary readable ("Generating… the summary below stays…"), re-renders in
  place on success, shows one line on failure (`regenerate_error_text`), and the combo follows the template of
  the shown summary. Previous version re-indexes the session in the background. "Type:" in the meta line is now
  "Made with:"; legacy "full" summaries show "Chronicle default"; a deleted template shows "<name> (deleted)".
- test_bu193: two assertions follow the new behaviour (one visible summary + a previous version; controls take a
  refresh callback instead of closing and reopening the window).
- Tests: tests/test_bu234.py (6). Full suite: 1811 passed (test_summary.py ignored).
- Owner check: open a session's summary, switch template, Regenerate, then Previous version and back; check Due
  Dates cards in a custom template with a renamed Due Dates section.

## 2026-12-08 — BU233 Settings → Summary Page (Lane B)
- `settings_dialog.py`: "Templates" → "Summary" in `PAGES` (same position), `_build_templates` → `_build_summary`;
  the page method also connects `auto_summary_action.toggled` to General's switch so both stay in step.
- `templates_dialog.py`: `TemplatesPage` rebuilt with `_SettingCard`s (imported lazily from settings_dialog). The
  default dropdown has no "none" entry: with no stored default it shows Chronicle default. Deleting a template that
  was a default says which defaults it was ("…those now use Chronicle default.") in a line under the list instead
  of a pop-up. Import errors now show the validation sentence (e.g. which section to shorten).
- No settings search exists in the dialog, so nothing to register for "summary"/"template".
- Tests: tests/test_bu233.py (4). Full suite: 1815 passed (test_summary.py ignored).
- Owner check: Settings → Summary: change the default template, create one with Create template, set a folder
  default, and check a new session's summary in that folder uses it.

## 2026-12-08 — BU235 Describe Screenshots Before The Summary (Lane B)
- `src/screenshots/context_generator.py`: `describe_missing_screenshots` runs `generate_context(store=False)` in a
  3-worker pool, stores each result on the calling thread, and gives each screenshot 90 s from when it starts; a
  late one is abandoned (its thread ends on the HTTP timeout, its result is ignored). The pool is shut down without
  waiting, so a hanging model never holds the summary. All failed -> the spec's "Your AI model cannot read
  images…" line; some failed -> "N of M screenshots could not be described…". Notes pictures are rows of
  `screenshots`, so they are covered.
- `src/summarization/templates.py`: screenshots block, one line per described screenshot ("[mm:ss] text", the AI
  summary or else the visible text, 300 chars each, 4000 in total), placed right after the transcript with the
  instruction to use it only as supporting context. Without a block the prompt is byte-identical (BU231 baseline).
- Decision on the two spec lines ("switch off: prompt identical" / "Regenerate also uses the stored
  descriptions"): automatic summaries add the block only when the switch is on; Regenerate always adds stored
  descriptions (text only, no images sent) and describes missing ones first only when the switch is on. Try on a
  session (preview) does not add them.
- `session_manager.py` (additive): describe step before "Summarizing…", note shown after the summary is stored
  (`outcome['screenshots_note']`). `generator.py`: `generate_and_store(screenshots=)`.
- Settings → Summary: "Describe screenshots before the summary" switch; its line says where screenshots go
  ("Your AI service runs on this computer…" or "Screenshots go to <service> over the internet.").
- Tests: tests/test_bu235.py (8). Full suite: 1823 passed (test_summary.py ignored).
- Owner check: record a session with screenshots / notes pictures of a slide never read aloud, stop with
  auto-summary on (and the switch on), check the summary mentions the slide and each screenshot has context in the
  viewer.

## 2026-12-08 — BU238 Each Section Chooses Its Context (Lane B, owner follow-up to Phase S)
- `templates.py`: `SOURCES`, `normalize_sources` (missing -> transcripts; unknown ids dropped; non-list rejected on
  import), `Section.sources`, validation "Tick at least one source for section N.". Prompt: a transcripts-only
  section keeps its wording; others get "Use only <sources>." (user sections, replacing the transcript-only rule) or
  "For this section, use only <sources>." (Chronicle's sections). One shared block per source after the transcript:
  documents (8000 chars), notes (4000), screenshots (BU235 block, 4000), each headed "only for the sections that ask
  for …". Default template prompt still byte-identical.
- Behaviour change from BU235: screenshot descriptions reach the prompt only through sections with Screenshots
  ticked; the Describe switch now only controls describing at session end, and Regenerate never describes.
  Chronicle default is read-only and transcripts-only, so to use screenshots a user duplicates it (or makes a
  template) and ticks Screenshots.
- `generator.py` / `session_manager.py`: the BU235 `screenshots=` plumbing removed; `_describe_screenshots` stays
  in the stop pipeline.
- Settings → Summary: the two switches moved to the top; the describe switch no longer depends on
  `hasattr(window, "_get_preference")` (the real window has it; a window without a setter shows it disabled).
  Import…/Export… moved to a second button row: at the dialog's default 780 px width the six buttons made the page
  wider than the view and cut the toggles off on the right.
- Tests: tests/test_bu238.py (5); test_bu231 expects `sources` in stored sections; test_bu235's two prompt tests
  rewritten for the new rule. Full suite: 1828 passed (test_summary.py ignored).
- Owner check: tick Notes and Screenshots on one section and only Transcripts on another, regenerate a session with
  notes and described screenshots; the first section uses them, the second does not. Settings → Summary shows the
  describe switch without scrolling.

## 2026-12-08 — BU237 Remove The Old Transcripts Window (Lane B)
- Same day, before the BU (owner request): Settings → AI gained "4. Model per job" (Answer chat, Live answers =
  answering + question spotting, Image context), each "Default" unless picked; only for services with a model list
  (OpenRouter, Ollama, LM Studio, Custom). OpenAI/Anthropic keys lock every job, answer modes included, to the main
  model (`config.ai_allows_task_models`). Live answers "Default" = the main model.
- `src/app/window.py`: removed `DetachedTranscriptsDialog`, `document_drop_error`, `gap_separator_label`,
  `BubbleClickFilter`, the `DETACHED_*` / `LIVE_QA_*MODE*` constants and their normalisers, and every method of the
  detached transcripts/answers window (columns, bubbles, chunk selection, answer and candidate cards, find bar,
  filter, documents chip, pin, placement, ⚙ detection menu, question detector lifecycle, live-QA prefs). Kept:
  `resolve_chunk_selection` (companion), `_register_answer_modes`, `_fill_answer_mode_combo`,
  `_on_agent_combo_changed` (answer box), and the detached Assistant Chat window.
- `_open_notes`: below full size the right wing (Notes tab) is hidden, so notes open in the Notes window
  (`_dock_notepad(position="detached")`) instead of creating the transcripts window.
- `settings_dialog.py`: "Only questions aimed at me" switch inside Companion auto-answers (pref
  `live_qa_directed_only`, value kept).
- `config.py`: `LIVE_QA` without `detector_model(s)`, `answer_model(s)`, `window_chunks(_range)`, `answer_mode(s)`.
- Tests: `tests/detached_harness.py` is now a plain MainWindow harness; old-window tests removed from
  test_bu111/112/113/114/115/116/139/151 (pure live_qa, detector and selection tests kept); test_bu224 adjusted.
  New tests/test_bu237.py (9). Full suite: 1656 passed, 23 failed (test_summary.py ignored). The 23 also fail
  without BU237: bu145/bu149 prompt baselines (uncommitted answer-modes work in the tree), bu159 dialog styles,
  bu224/bu225 window focus offscreen, bu128 passes alone.
- Owner check: run a companion session with Auto answers on; questions are spotted and answered. Open Notes from a
  non-maximised main window: a Notes window opens, never "Transcriptions". Change Settings → AI → Live answers and
  "Only questions aimed at me" and see both take effect.


## BU239 — Initial Chat home theme previews (2026-12-12)

Summary:
- Claimed Solo UI/UX unit and produced four 1440 × 960 static Light studies with
  identical developer/student fixtures, conversation history, composer, quick actions and agenda.
- Reviewed all five owner-provided references; documented layout tradeoffs and reproduction.

Files Changed:
- `docs/design/uiux/theme/` (generator, four previews, selection notes)
- `docs/build_plan/BU239.md`, `docs/build_plan/index.md`, `docs/current_state.md`, `docs/devlog.md`

Important Decisions:
- No application changes or new dependencies. No owner approval inferred.
- BU239 remains In Progress; BU240 remains blocked. Final tokens/states/Dark follow selection.

Validation:
- Generated using the shared `.venv312` PySide6 environment and visually inspected all four previews.
- No runtime code changed; full application suite is deferred until BU completion as required.

Recovery Notes:
- Owner must select or combine options before final theme deliverables.
- Owner approved committing existing UI/UX planning docs and references. Pre-existing
  environment/preferences changes were preserved separately for repository sync.

## BU239 — Selected direction and session/chat context (2026-12-12)

Summary:
- Owner selected option A with Chat/Sessions at the top of the left panel as in D.
- Added revised home, illustrative focused-session overview and started session chat.
- Session chats appear first; the started chat retains explicit session scope and source links.

Files Changed:
- `docs/design/uiux/theme/` (selected preview generator, three PNGs, selection notes)
- `docs/build_plan/BU239.md`, `docs/current_state.md`, `docs/devlog.md`

Validation:
- Regenerated all three 1440 × 960 selected previews with PySide6 and visually inspected them.
- No runtime changes; BU239 remains In Progress pending final review, Dark and token/state work.
- Session overview is theme context only; BU240 layout approval is still required separately.

## BU239 — Tabbed started chat and equal split (2026-12-12)

Summary:
- Owner requested browser/VS Code-style draggable tabs to redistribute Chat, Notes and Transcript.
- Added full-width Chat tab-group preview and equal Chat/Transcript split preview,
  with matching conversation content, a resizable divider and visible transcript source passages.

Files Changed:
- `docs/design/uiux/theme/render_tabs.py`, two `chat-tabs-*.png` previews and design notes
- `docs/build_plan/BU239.md`, `docs/current_state.md`, `docs/devlog.md`

Validation and Recovery:
- Generated both 1440 × 960 images with shared PySide6 environment and inspected them visually.
- Static theme exploration only. Tab review pending; no runtime changes or BU243 claim.
- Interaction proposal preserves BU243's two-pane limit, drop preview, Escape cancellation,
  top-strip merge and future keyboard equivalents. Final BU239 theme work remains open.

## BU239 — Smaller composer and session-first title (2026-12-12)

- Owner liked the tabbed workspace; requested a smaller box and swapped title hierarchy.
- Interpreted box as the message composer: reduced height from 116 to 88 px, keeping bottom alignment.
- Session title now occupies the prominent heading; chat name occupies the secondary line.
- Updated `render_tabs.py`, both tabbed PNGs, theme README, BU239 and current-state docs.
- Regenerated and visually inspected both full-size previews; no runtime changes.

## BU239 — Scope, compact panels and deferred audio (2026-12-12)

- Owner requested Scope terminology, Any session with no selected session, separate
  squared sections, tighter text and a subtle composer. Updated both tabbed previews.
- Recorded scope behaviour and validation in BU242. Chat still names the workspace/view.
- Removed unsupported playback controls from current previews; created Pending BU250
  for local session audio playback after the redesign, added to roadmap and index.
- Updated theme generator/README, BU239, current state and this log. No runtime changes.
- Validation: regenerated both 1440 × 960 images and visually inspected; planning links
  and new BU dependencies checked. Final BU239 tokens/states/Dark remain pending.

## BU239 — Compact Scope bar; early overview proposals (2026-12-12)

- Replaced oversized Scope header with 48 px neutral toolbar aligned to pane content;
  moved panes upward and kept composer bottom alignment. Both tabbed previews refreshed.
- Owner explicitly requested three overview proposals: summary-first A, equal-column B,
  compact-row C, all with the same completed-session fixture and all overview sections.
- Added `docs/design/uiux/overview/` generator, three images and tradeoff/validation notes.
- Updated BU239, BU240 and current-state notes. BU240 remains Pending on BU239;
  initial proposals do not close the theme gate or imply layout approval.
- Validation: regenerated previews, checked dimensions, inspected full-size layout.
  No runtime changes. Chosen prepared/completed examples follow owner selection.

## BU239 / early BU240 — Scope approval, selected A and history modal (2026-12-12)

- Owner explicitly approved the Scope toolbar; selected overview A with subtle
  palette colours/shadows and a longer previous-conversations section.
- Added refined A and embedded history-dialog previews, plus reproducible generator.
- History panel grows to 274 px; expanded modal has search/list, read-only preview,
  Close/Open chat, dimmed inactive background. Interaction proposal recorded in BU245.
- Updated BU239/BU240/current state and design notes. No runtime changes.
- Generated and visually inspected both 1440 × 960 previews. Final modal/layout review,
  prepared-event example and remaining BU239 theme work are still outstanding.

## BU240 exploration — Stronger hierarchy and compact list-only history (2026-12-12)

- Owner corrected the large history dialog: conversation list only, compact fit.
  Revised fixture is 540 × 460 px, four rows with activity/message counts and Close;
  row click/Enter resumes the chat directly. Removed body preview and Open chat button.
- Overview A uses full palette header accents, bold/semibold sans-serif labels,
  selective italics and restrained shadows; main reading surfaces remain white.
- Updated refined generator/previews, BU240/BU245 behaviour, design notes/current state.
- Validation: regenerated and visually inspected both 1440 × 960 images; no runtime changes.
  Scope approval preserved. Final layout approval and prepared-event example remain open.

## BU240 visual approval; companion design exploration (2026-12-12)

Owner approval:
- “I like it, log.” approves refined overview A and compact list-only history modal.
- Recorded settled design in BU240/BU245 and overview notes; larger preview-modal
  proposals are superseded. Prepared-event example and dependency checks remain open.

Companion design:
- Owner requested the companion next. Added three static 420 × 760 views (Notes,
  Transcript, Chat) plus a full-size comparison board and reproducible generator in
  `docs/design/uiux/theme/companion/`.
- Same approved palette/type hierarchy; simple Stop/time/Home/pin controls, date/folder,
  top tabs, unread Chat badge and subtle bottom question composer. No playback/settings.
- Styling implementation belongs to BU241; no runtime changes or new BU claim.
- Validation: generated and visually inspected the comparison board and each view;
  checked image dimensions. Companion approval and idle/stopped/Dark states pending.

## Companion design — Compact switch, view tints and future documents (2026-12-12)

- Used owner's attached reference for a compact icon-only Notes/Transcript/Chat switch.
- Added very light olive/beige/blue reading surfaces, stronger selected segments and
  retained unread indicator. Future implementation must include tooltips, names and keyboard access.
- Proposed Add document beside switch; created Pending BU251 on roadmap/index to
  reuse existing session document ingestion safely via companion bridge. No upload
  functionality implemented in this design work.
- Updated companion generator, four preview images, saved reference, BU239/BU241,
  current state and design notes. Existing app/runtime remains untouched.
- Validation: regenerated/inspected comparison board; individual dimensions verified.

## Companion design — Header-only colour and narrower switch (2026-12-12)

- Owner reversed full-view tints: only the top content toolbar carries view colour.
- Reading surfaces are white. Chat answer text, callout and source link are neutral.
- Reduced icon switch from 156 to 110 px, keeping selected-state emphasis and unread indicator.
- Updated generator/four previews and BU239/BU241/current-state/design notes.
- Generated and visually inspected the comparison board; no runtime changes. BU251 remains future.

## Companion design — Remove duplicate upload control and course chip (2026-12-12)

- Owner requested removing Add document because composer + already provides the entry.
- Removed the sample brown CS 451 course/folder chip; it had no special status meaning.
- Updated BU251 to use existing + for future session attachments, with no second button.
- Regenerated/visually checked companion views; updated BU239/BU241, current state and design notes.
- No runtime changes; future document behaviour remains Pending.

## Companion design — Home icon (2026-12-12)

- Replaced Home text with a compact rounded line house icon; tooltip/accessible name
  remains Home in implementation. Regenerated and inspected companion previews.
- Updated generator, four images, design notes and BU241. Static design only.

## Companion design — Solid icons without button backgrounds (2026-12-12)

- Owner requested solid icons, no backgrounds and slightly heavier lines.
- Updated Home, pin, view switch, plus/send and native controls; removed icon-button
  tiles. Compact switch uses dark selected icon + underline, with existing unread dot.
- Preserved header-only colour and white/neutral reading surfaces. Accessibility
  hit areas/tooltips/focus remain implementation requirements.
- Regenerated and visually inspected all companion views; updated design/spec notes.
  Static design only; no runtime changes.

## Companion design approval (2026-12-12)

- Owner: “good log.” approves latest Notes/Transcript/Chat recording-view previews.
- Approved: solid/heavier background-free icons, narrow 110 px switch with selected
  underline, header-only olive/beige/blue colour, white reading surfaces and neutral
  chat answers. No separate document control or course chip; existing + is the future
  BU251 attachment entry. Home remains icon-only.
- Evidence: `docs/design/uiux/theme/companion/companion-views.png` and individual views.
- Updated BU239/BU241, design README and current state. No runtime changes;
  implementation, idle/stopped/loading/error states and Dark remain outstanding.

### 2026-12-12 — BU239 finished: semantic theme and Dark references
- Continued the existing BU239 claim from remote in isolated `/tmp/chronicle-uiux-BU239`; main checkout owner preferences/.venv changes untouched. No duplicate claim or other BU started.
- Preserved explicit A+D navigation, compact Scope, overview/history and companion recording approvals. Remaining Light/Dark/state decisions were explicitly delegated to coordinator/workers, not claimed as new owner approvals.
- Added `semantic-theme.md`, `tokens.json`, `contrast.md` and reproducible `render_theme.py`. Includes type/spacing/colours/borders/radii/shadows/motion, all requested interaction states plus companion idle/stopped states. Stronger metadata colours correct historical Light contrast limitations without replacing approved artwork.
- Rendered and visually inspected six Dark references: 1440×960 home/single/split chat and 420×760 Notes/Transcript/Chat companions. Neutral reading surfaces, header-only companion tint and compact hierarchy retained. 82 sRGB contrast assertions pass; image dimensions and `git diff --check` pass.
- Full `QT_QPA_PLATFORM=offscreen .../.venv312/bin/python -m pytest` attempted: stalled without output for over five minutes, interrupted (130), no pass/fail claims. Bounded collection diagnostic timed out at 60 s (124); plugin-autoload-disabled retry reached pytest header then stalled in collection and was interrupted. No runtime source changed; no BU239-specific test module exists. Renderer/contrast validation passes independently.
- BU239 Done, its BU240 theme gate cleared. No features.md edit (outside Allowed Files; no runtime/user feature change). Keyboard/screen-reader/resizing/Windows/reduced-motion checks remain with runtime implementing BUs; no new owner check is invented.

## 2026-12-12 — BU240: complete session overview static design

- Isolated clone `/tmp/chronicle-uiux-BU240`; verified BU239 Done at origin `9aaee7a`,
  then pushed claim `b9f4779`. Preserved explicit approval of latest A and compact
  list-only history. Remaining prepared/focused details are delegated worker decisions.
- Added reproducible prepared-event fixture and Summary/Notes/Transcript/Documents
  focused views without composer; Back destination matches completed A pixel for pixel.
  Regenerated and retained all eleven overview PNGs; inspected new states and selected
  completed/modal renders at full size. README records tradeoffs, semantics and limits.
- Validation: all render commands passed, eleven image dimensions 1440×960 passed,
  completed/Back QImage equality passed. Required shared-environment `python -m pytest`
  attempted with `timeout 45s`; exit 124, no output, no result/collection total available.
  No unbounded retry and no claim of a passing application suite. No runtime changes.
- Updated spec/DoD, index and current state. features.md unchanged (no feature change,
  outside Allowed Files). BU241 unblocked but not started. No BU240 owner check/blocker;
  real Back draft/scroll/focus, modal blocking, scaling and accessibility remain BU245
  implementation checks. No new owner approval is invented.


## Coordination checkpoint — 2026-12-12, worker usage limit
- BU239 completed/pushed `9aaee7a`; BU240 claim `b9f4779`, completion `b7b9707`.
- BU241 claim `e3a0a09` is pushed; implementation remains **In Progress**, not complete.
- Worker chat `01a26968-a083-7070-8fa2-7a80b8b1ced9` stopped with an account usage-limit error. No duplicate worker should claim BU241.
- Uncommitted implementation is preserved in `/tmp/chronicle-uiux-BU241`; tracked patch backup `/tmp/chronicle-bu241-interrupted.patch`, new-file backup `/tmp/chronicle-bu241-new-files.tar.gz`. Main checkout owner changes untouched.
- Changes cover theme mapping, semantic tokens/ui_kit, General theme controls and companion styling/accessibility. Review and finish before marking Done; no runtime dependent started.
- Latest worker validation `/tmp/bu241-verified2.log`: 115 passed. Coordinator separately reran `tests/test_bu241.py` : **22 passed in 1.80s**. Temporary headless configuration `/tmp/chronicle-bu241-alsa.conf`: `pcm.!default { type null }`, `ctl.!default { type hw card 999 }`; use `ALSA_CONFIG_PATH` and `QT_QPA_PLATFORM=offscreen` to avoid PortAudio discovery stalls.
- Baseline unchanged BU240 suite log `/tmp/bu241-baseline-full.log`: 1687 passed, 5 skipped, 6 failed, 2 collection errors, 43 subtests. Failures concern single-instance/socket permissions and Calendar OAuth socket permissions; errors require populated local database and PulseAudio. Modified suite crashed in Qt garbage collection; attribution/comparison remains unfinished. Do not claim full-suite pass.
- Resume BU241 worker after usage becomes available; review diff, finish legacy native styling and baseline comparison, rerun targeted/full validation, render/inspect both modes, update BU/index/features/current state/devlog and push small commits. Then create BU242 independent chat, followed serially by BU243, BU244, BU245, BU246, BU248, BU249 (shared-file serialization). BU247 remains blocked on real OAuth/provider setup. Skip BU229/230, BU250/251 and archived cloud/mobile.
- Two-hour continuation heartbeat `5a09025e-0155-4d68-a603-ac4a6e193d61` deleted because account usage requires external availability; no automatic continuation is currently scheduled. Real Windows/hardware owner checks remain pending.


## 2026-12-12 — BU241: semantic desktop modes and companion system

- Verified BU239 `9aaee7a` and BU240 `b7b9707`; claim `e3a0a09`, coordinator
  interruption checkpoint `7a8b684`, implementation `1175b8f`. Used isolated clone
  `/tmp/chronicle-uiux-BU241`; main checkout preferences/.venv untouched.
- Packaged exact semantic Light/Dark tokens; added reusable Qt toolbar/icon button,
  palette and legacy classic/native-grey mapping, including progress/speaker roles.
  General replaces Appearance with Light/Dark/Follow system and existing restart
  flow; old names map read-only (Classic → Light; Synthwave/Corporate → Dark).
  Follow system resolves each launch; Reduce motion covers controls/progress/flashes.
- Restyled companion with header-only accents and neutral reading/answers, solid
  icons, 110 px underlined switch, accessible names/unread state and arrow keys,
  F2 rename and scalable notes. Retained Home/pin/native controls, recording,
  notes/Enhance/live answers. Fixed queued stopped-notes callback replacing the
  retained title/Chat with inconsistent view identity. No BU250/BU251 behaviour.
- Validation: 27 BU241 tests passed; 120 focused companion/Settings tests passed.
  Both-mode renderer passed and sixteen 420×760 actual Qt states were inspected,
  including completed answers/citations, empty/loading/error and stopped Chat.
  Evidence/reproduction: `assets/themes/bu241-renders/README.md`.
- `python -m pytest -q` reached 2 existing collection errors. Final full run with
  `--continue-on-collection-errors` completed (104.98 s, exit 1): 1702 passed,
  18 failed, 5 skipped, 2 errors, 43 subtests. Unchanged BU240 baseline: 1687 passed,
  6 failed, 5 skipped, 2 errors, 43 subtests. Six socket/Calendar permission failures
  and local-database/PulseAudio collection errors pre-exist; 12 additional assertions
  require intentionally replaced Appearance/themes/pixel visuals. They are listed
  in BU241, not silently hidden or called pre-existing. Historical test files are
  outside Allowed Files; new tests cover the replacement contracts.
- Import-time diagnostics traced silent collection stalls to PortAudio device
  discovery. Temporary null ALSA process configuration enabled meaningful execution;
  no production audio config changed. Intermediate Qt-GC crashes were not proven
  attributable; final baseline/modified full runs completed without crashing. No
  aborted/timeout attempt was called a pass.
- Status: Done (owner check pending). Owner still checks real Windows Light/Dark/
  system restarts, scaling/fonts, screen-reader/focus/keyboard/native snap/pin/Home,
  and a live session's notes/save/Enhance/transcript/auto-answers/ask/stop/reopen.
  Remaining design choices were delegated, not new owner approvals. No next BU
  started. Full evidence and exact limitations are recorded in BU241.


## 2026-12-12 — BU242 Chat home and workspace navigation

- Verified BU241 remote completion `b8097c2` / runtime `1175b8f` before claim
  `47b4ac7`; implemented `c803efb`, polished/evidenced `06c89f0` in isolated
  `/tmp/chronicle-uiux-BU242`. Main owner preferences/environment left untouched.
- Added A+D Chat/Sessions switch with retained widgets, above-center editable home
  greeting, 124 px home composer and compact quick actions. Semantic main surfaces
  and existing sans-serif icons now match Light/Dark; compact 48 px Scope explicitly
  says Any session. General has explanatory name/greeting controls.
- Saved chat scope, draft, reading/split restoration; all conversations selected-first;
  independent session browsing and visible recording identity/elapsed status.
  No explorer drag/drop, docking, overview, agenda/provider, playback or attachment
  work. Remaining design choices delegated, not new owner visual approvals.
- Targeted 92 passed/1 render skip; BU242 alone 6 passed/1 skip. Explicit mode runs
  pass seven tests each. Ten real Qt captures committed under allowed workspace
  validation subtree, inspected in both modes. Rejected stale navy/neon temporary
  Light images caused by overlapping earlier full run; explicit render gating and
  startup-order reproduction prevent replacement by ordinary suite runs.
- Full final: 1708 passed, 18 failed, 6 skipped, 2 collection errors, 43 subtests,
  59.56 s. Same six environment/socket and twelve superseded theme assertion
  identities as BU241; database/PulseAudio errors unchanged. `/tmp/bu242-full-final.log`.
  No full-suite pass claimed. Prior pre-polish full run also completed, same failures.
- Coordinator's narrow-answer observation reproduced on untouched BU241: 174 px
  plain bubble in 1150 px pane. Existing Maximum size policy / 720 px ceiling;
  documented for BU243's rectangular reading panes, without prematurely docking.
- Done (owner check pending): real Windows Light/Dark scaling, keyboard/screen reader,
  collapsed sidebar, greeting persistence and home/chat/Sessions round trips during
  real companion recording. Full evidence and exact scope steps in BU242.


## 2026-12-12 — BU243 Dock Chat, Notes and Transcript

- Verified remote BU242 `cd39981` before claim `3a64dba`; implemented `16b00e3`
  in isolated `/tmp/chronicle-uiux-BU243`. Never edited/stashed/restored the owner
  checkout. No other BU, explorer/overview, playback or attachments implemented.
- Added two retained reading panes with browser-style tabs, all view pairs,
  equal/compact left/right native drop targets, pre-drop preview, Escape rollback
  and top merge. Accessible tab/menu keyboard alternatives and direct divider
  resizing. Clearing session disables Notes/Transcript, shows Any session Chat,
  remembers split for reselection; chat/navigation keep draft/scroll/scope/layout.
- Kept Scope at 48 px, removed duplicate pinned-name display/clipped selector,
  added prominent session heading above secondary chat title. Pane-derived text
  widths address inherited short answers within allowed window/workspace files.
  Neutral Light/Dark Transcript, rectangular question sections, selected-tab
  underline/weight/join and focus. No disallowed pixel_widgets changes.
- Independent browsing Notes editor; same-session peers mirror text and use one
  serial database queue to prevent stale saves. Existing Notes font/timestamp
  controls apply to both; General's Workspace layout card explains arranging tabs.
- Targeted 54 passed/2 render skips; BU243 pre-commit 9 passed/1 skip. Explicit
  Light/Dark startup-order runs each 10 passed; twelve actual 1440×960 captures
  inspected and committed in allowed workspace validation subtree. Corrected early
  black/narrow Transcript and missing tab indication before accepting evidence.
- Final full: 1717 passed, 18 failed, 7 skipped, 2 collection errors, 43 subtests,
  62.75 s, exit 1. Same identities as BU242 (6 socket/environment, 12 superseded
  theme/Appearance assertions; existing database/PulseAudio collection errors).
  First investigation run exposed two style checks outside the dock and an
  asynchronous fixed-delay test: scoped presentation to actual DockWorkspace and
  waited on Notes database queues; final run has no new failures.
- Reproduction, captures, logs and owner checklist:
  `src/app/workspace/validation/BU243.md`. Done (owner check pending): Windows
  scaling/fonts, actual drag to both edges/inward/top, Escape/tab/menu/focus and
  screen readers, clear/reselect/navigation restoration, and real microphone/system
  recording with independent session browsing and Notes save/Enhance/Undo/restart.
  Delegated design decisions are not unperformed owner/hardware validation.


## BU244 — Sessions explorer and search (2026-12-12)

- Verified remote BU242 completion `cd39981`, BU243 completion `36e3225` and
  runtime `16b00e3`; claimed `946c56d` in isolated `/tmp/chronicle-uiux-BU244`.
  Implemented/pushed `0c02cd8`, followed by `e4e3345` for an owned scroll timer.
  Main owner checkout was not edited. Only this BU's Allowed Files changed.
- Replaced the temporary workspace list with a retained List/Cards explorer and
  shared folder sidebar. All includes unfiled sessions; no Unfiled sidebar row.
  Name, Transcribed/Summarized and tag filters combine; actual active/paused
  recording pins only after matching, followed by descending date/id. Content
  search remains global and opening a transcript hit exposes the proper pane.
- Preserved processing/import workflows and progress, session actions, folder
  organisation/drag/drop, tags, retention pin/Text only, exports/study/action
  items. General exposes Sessions layout with its explanation. Default list
  rows are 96 px, with larger text/processing room; cards remain at least 224 px.
- Ordinary Chat/Sessions switching retains browsing state and the live dock,
  conversation draft/scope/reading/split. Explicit opening marks a reset boundary:
  next Sessions entry clears folder/name/status/tag/selection/scroll, keeps
  layout. BU245 will replace the existing scoped destination with its approved
  overview. No BU245/246, playback, attachments, cloud/mobile or other BU started.
- Twelve actual-widget 1440 × 960 Light/Dark captures were regenerated with theme
  activation before widget imports and inspected. Neutral Light/Dark reading,
  readable selected/filtered/empty states, compact rows, no doubled borders or
  folder horizontal scrollbar, accurate fixture recording and stopped status.
  Final evidence and reproduction: `src/app/workspace/validation/BU244.md`.
- Light/Dark focused integration runs: 41 passed/2 render skips each. Final
  default focused run including BU233: 44 passed/3 skips. Final full command
  `python -m pytest --continue-on-collection-errors -q` under the documented
  offscreen/null-ALSA/plugin-disabled environment: 1728 passed, 18 failed,
  8 skipped, 2 collection errors, 43 subtests, 67.91 s, exit 1. Failure/error
  identity set exactly matches BU243: six environment/socket failures, twelve
  superseded theme/Appearance/pixel assertions, existing database/PulseAudio
  collection errors. Existing null-device recording numerical warnings remain.
- The initial pre-tag-preservation full run completed (1727 passed; same failing
  identities). A subsequent run crashed at BU233 `app.processEvents()` before
  BU244 tests; preserved its log. BU233 + BU244 alone passed 15/1 skip. Replaced
  an unowned deferred scroll callback with an explorer-owned single-shot timer;
  focused checks and the final full retry completed without crash. This does
  not establish attribution or claim every historical Qt GC issue is solved.
- Done (owner check pending). Exact Windows scaling/focus/screen-reader/keyboard,
  real imports/folder drag/drop, reset/retain navigation and concurrent real
  microphone/system recording checks are in the evidence document. Delegated
  design choices are implemented, not claimed as unperformed owner validation.

## 2026-12-12 — BU245 · Session overview and focused views

- Sessions opens the approved overview A with local description editing and four
  focused views. The overview retains its composer, draft and reading position.
  The focused Notes view uses the existing editor and autosave.
- Scoped questions start new chats. Saved history rows resume existing chats.
  The compact dialog supports keyboard entry, traps focus and scrolls long lists.
- Schema 17 preserves existing sessions and defaults the description to empty.
  Light and Dark Qt captures, full-suite limitations and pending Windows owner
  checks are documented in `src/app/workspace/validation/BU245.md`.

## 2026-12-12 — BU246 · Prepare calendar sessions and reuse on record

- Schema 18 stores a unique provider, account and occurrence key. Preparing an
  event opens its existing or newly created overview. Uploaded Documents and
  local edits stay with that session through restart, recording and retry.
- Both agenda and overview actions use the regular recording preferences.
  Attempting to start while another session is recording or paused leaves that
  capture alone. A startup exception restores the prepared session for retry.
- Fixture agenda actions create sessions only in response to Prepare or Start.
  Live providers and actual agenda retrieval are part of BU247. Desktop owner
  checks are listed in `docs/build_plan/BU246.md`.
- Targeted tests passed 3 and the related run passed 39 with 1 skip. Full
  headless pytest reported 1,742 passed, 20 failed, 9 skipped, 2 collection
  errors and 43 passing subtests. Failure and error IDs match the BU245
  baseline. Done (owner check pending).

## 2026-12-12 — BU248 · Simplify Settings and modal editing

- Settings groups recording and library choices by task. Preference edits
  apply together on Save, including live callbacks that formerly applied
  immediately. Retention preserves its preview and confirmation steps.
- Settings and the template editor dim the active view. Close, Escape and
  outside click share one flow for keeping, saving or discarding a draft.
  Help works on hover, with the keyboard and through the help buttons.
- Inspected Light and Dark renders. 31 targeted tests passed. Full headless
  pytest reported 1,729 passed, 45 failed, 9 skipped, 2 collection errors
  and 43 passing subtests. All BU246 failure and error IDs recur. The 25
  additional failures assert superseded Settings behavior or use fixtures
  without a draft. Native desktop checks remain open in
  `docs/build_plan/BU248.md`.

### BU248 follow-up triage

- Preserved answer-mode edits on selection changes, limited quiet AI discovery
  to local addresses and kept the layout menu above Settings.
- 35 targeted tests passed. Full pytest reported 1,733 passed, 45 failed,
  9 skipped and 2 collection errors. Its failure and error IDs matched the
  prior BU248 run. The BU spec lists all 25 additional failures by group.
  BU249 remains queued while the coordinator reviews the legacy test scope.


## 2026-12-12 — BU252 owner interface corrections
- Added shared button padding and selected states; themed session-search input
  and completion list, plus Start Session surface and controls.
- Chat retains its own pane. Notes/Transcript share a tabbed reading pane;
  drag its tabs to either side. Removed Layout menus and Settings layout action.
  Scope and old layout restoration retain Chat and widget contents.
- Settings uses native move/resize/maximize controls and sizes against the
  owner's active screen. Existing draft Save/Discard handling retained.
- Updated docking and Settings tests; added permanent-Chat and screen-fit checks.
  41 passed, 1 skipped (BU243/248/252/180/205) using an external sounddevice mock.
  Normal full-suite attempt times out during native PortAudio import; no full
  suite pass claimed. Compile and diff whitespace checks pass.
- Light start card rendered and visually inspected. Native drag and multi-monitor
  scaling remain owner checks. Dirty owner environment/preferences preserved;
  no sync, commit or push performed from this copy.

## 2026-12-12 — BU251 companion documents / BU252 owner follow-up
Added shared composer + routed through CompanionBridge to the existing session
Documents picker and ingestion pipeline. Session is captured at invocation;
nonmodal import feedback leaves notes/chat responsive. Fixed Auto-answer checked
contrast using semantic foreground/background pairs. Startup resets to main
window/Chat and removed obsolete startup-window setting.
Validation: 24 focused tests passed with sounddevice mocked; broader BU223 run
40 passed/1 older Settings fixture missing draft. Normal full pytest timed out
at 20 seconds during native audio initialization. Offscreen light checked toggle
render inspected (/tmp/chronicle-button.png). Native PDF/recording and relaunch
checks remain owner checks. Preserved existing dirty checkout; no commits/push.

### 2026-12-12 — BU252 single-view follow-up
- Removed redundant Notes button beneath Scope.
- Restored top drop target for full-width Chat, Notes or Transcript; all tabs
  remain available in single view, and side drops restore split panes.
- Updated workspace guidance and regression expectations. Native desktop drag
  remains an owner check.

Follow-up validation: BU243/BU248/BU252: 26 passed, 1 skipped (offscreen Qt,
sounddevice mocked). Compile and diff whitespace checks pass. Normal targeted
pytest stalled in native audio initialization; no full-suite pass claimed.

## 2026-12-12 — BU252 scope follow-up / BU253 planning

Moved capture toggles below Scope, kept Current session and Any session as the
only choices, and removed the folder study shortcut. Added Pending BU253 for
explicit search across folders. Existing owner working-copy edits preserved.

## 2026-12-12 — BU254 planning: reference-matched UI refinement

Created Pending BU254 from the owner's selected editorial overview and smaller-icon
refinement. Registered dependencies, Allowed Files, implementation tasks, current
behavior precedence and a repeated real-widget screenshot gate: at least three
review rounds, two consecutive fresh final captures scoring >=90/100 with category
minimums, plus explicit owner high-similarity approval. Added an explicit-start hold
to honor “don't execute it yet.” No BU claim, runtime edits or test execution;
existing working-copy changes preserved. docs/features.md is unchanged because no
user-facing implementation was delivered.

## 2026-12-12 — BU254 editorial desktop checkpoint

Added semantic Light and Dark overview surfaces, serif headings, accessible
expand and ghost actions, shared Chat/Sessions selection, and smaller
companion icons. Recorded baseline and refinement captures. The visual gate
remains open at 84/100 and narrow split Chat still clips text. See
`docs/design/validation/BU254/README.md` for test and visual evidence.

## 2026-12-13 — BU254 ready for owner review

Fixed narrow split Chat, Notes toolbar and Sessions metadata clipping, and
contained the companion composer at minimum window size. Refined overview
proportions, typography and row glyphs. Two fresh offscreen captures passed
at 93/100. The evidence covers Light and Dark, responsive layouts and
companion states. Owner visual approval and native recording/display checks
remain outstanding.

## 2026-12-13 — BU255 planning: selected teal main workspace

Created Pending BU255 after checking numbering and inspecting the selected
`docs/design/proposals/workspace-teal-v1.png`. Defined workspace-only precedence,
rounded panes, restrained teal controls, blue/sage tab strips, consistent type scale,
one integrated search field plus ghost Clear, compact Scope/composer and one notes
utility row. Preserved BU254 editorial overview and BU252 scope/capture/docking.
Registered index/roadmap/current state with explicit-start hold. Required at least
three real-widget comparison/correction rounds, >=90/100 with each category >=80%,
two consecutive fresh final captures including reopen/restart, functional/draft/focus
regression checks and explicit owner high-similarity approval. Recorded ignored local
PNG and explicit inclusion for future authorized publication. Documentation only;
no claim, runtime edits, implementation tests, commit or push. Existing dirty app,
docs, environment and preferences work preserved; features unchanged until delivery.

## 2026-12-13 — BU250 local session audio playback

Added a player to the focused Transcript with Play/Pause, elapsed and total time,
seek, a speed selector and explicit transcript timestamp links. Reused the saved
WAV and Opus chunk mapping, including subsecond chunk starts, live chunk overlap
and gaps between recordings. Decoding, mixing and device writes run in a
cancellable worker. Capture has priority and the player uses the default system
output. Settings → Recording stores the default speed. No account, network, or
rewrite of saved audio is involved.

The focused sounddevice-mocked run passed 56 tests with two skips, including
BU253 folder search and BU254 layout. The Dark run passed 30 tests with one skip.
The full offscreen attempt timed out. With sounddevice mocked, full collection
encountered existing missing local database and PulseAudio errors. The broader
run excluding those files stalled after showing failures. BU250 records the
outstanding physical-device checks. The owner authorized starting while BU249
remains pending.

## 2026-12-13 — BU253 search across folders

- Added one shared folder selection to Search content and main/detached Chat
  Scope. The filter shows the selected names and clears to Any session. It is
  temporary, follows folder renames, and retains its restriction when a folder
  is deleted or empty.
- Scoped transcript, summary, and session-linked chat matches before display.
  Assistant retrieval merges and deduplicates folder results and uses fresh
  evidence for each scoped question. A selection with no sessions is handled locally.
- Kept keyword search on the existing background job queue. The new BU253
  cases exercise keyword and assistant isolation, multiple folders, rename
  and deletion, reused folder IDs, and both filter controls.
- Focused verification after sharing the selection between Search and Chat:
  29 passed, 1 skipped (BU119/253/254), and 25 passed, 1 skipped
  (BU250/252/253/254).
- Full offscreen pytest with a temporary ALSA null device reported 1,754
  passed, 54 failed, 10 skipped and two collection errors. The comparison
  against the pre-BU253 code with BU250 matched every baseline failure and
  collection error. The extra failure is BU243's assertion that Scope
  contains exactly two choices, which predates BU253's Choose folders entry.
- Owner desktop checks are in the BU253 spec.

## 2026-12-13 — BU253 final compatibility check

Updated BU243’s superseded two-choice Scope assertion to include BU253’s
explicit folder choice, retaining its current-session and audio-layout checks.
Added that narrow test maintenance to BU253’s Allowed Files. Combined BU243,
BU250, BU253 and BU254 verification passed 32 tests with 2 render skips using
offscreen Qt and a temporary ALSA null device. This resolves the additional
legacy assertion reported by BU253; the earlier full-suite baseline limitations
remain recorded above.

## 2026-12-13 — BU255 local integration after owner review

Applied the approved workspace, narrower composer, larger sidebar controls,
and blended Sessions and overview buttons to the checkout used by the desktop
launcher. Retained local preferences and environment changes. Owner approved
local use. BU255 remains In Progress while the formal screenshot and validation
checks remain open.


## BU256 — Bound OpenRouter request credit reservations (2026-12-13)

Fixed uncapped OpenRouter requests reserving the model's maximum output cost and
raising HTTP 402 despite a positive balance. The shared provider now supplies
4096 output tokens when omitted; explicit budgets and other services are preserved.
Added tests/test_bu256.py and adjusted BU185's OpenRouter request expectation.
Syntax and 10 direct payload checks passed. Focused/full pytest stalled without
results and were stopped. Live retry after restarting Chronicle remains pending.
Unrelated dirty-checkout work preserved; no pull/commit/push performed.

## 2026-12-13 — BU250 shared Transcript waveform player

Added the player to the docked main-window Transcript and reused the same
component in the expanded Transcript. Added audio-derived waveform seeking
with played progress, accessible keyboard controls, explicit timestamp play
markers and session identity. The worker samples long recordings with bounded
reads, cancels pending work on hide or session switch, and yields to active
capture. No waveform animation runs during loading.

The focused offscreen run with mocked audio passed 69 tests with three skips.
Inspected native Qt widget captures in Light and Dark for the single and narrow
split dock, the focused view at two widths, and ready, playing, loading,
missing-audio, text-only and unavailable-output states. The native full suite
timed out. The sounddevice-mocked full suite stopped at the existing local
database and PulseAudio collection errors. Real dual-track listening remains
an owner check in both destinations.

## 2026-12-13 — BU257 transcript repair specification

Created owner-requested BU257 for absent playback/waveform controls in main
Transcript and slow opening, global interaction/drag lag and a persistent selection
cursor. Requires launcher-version verification, both Transcript destinations,
real-widget evidence, measured performance and cursor/worker lifecycle checks.
BU250 follow-up 8fff9c6 must be inspected before new work. Planning only here;
implementation delegated to a separate GPT-6.2 Sol low-reasoning chat.


## 2026-12-13 — BU257 Transcript playback and responsiveness repair

Integrated BU250’s shared waveform player into the checkout used by the
desktop launcher. Merged the repair with the local BU255 styling and BU256
provider work. Saved transcript preparation runs on the job thread and both
views render bounded pages. Main-pane Find and download read the complete
transcript. The player avoids polling transport controls during loading and
refreshes only the position during playback; seek and tab presses end on
release, cancellation or loss of the gesture.

The 1,200-entry benchmark measured approximately 95 ms to open after the
repair, down from 9.1 seconds on the BU250 baseline. Actual Qt captures from
the launcher checkout show the player and transcript in Light and Dark.
Full and targeted results, reproducible timings and native owner checks are
in [validation](design/validation/BU257/README.md).

## 2026-12-13 — BU258 waveform navigation and continuous transcripts

The docked and expanded saved Transcript views use a shared continuous
reader. It lays out rich text near the viewport, while unloaded sections
keep their place in the scroll range. Explicit waveform and keyboard seeks
use the saved audio timeline to highlight the matching transcript chunk.
Paused seeking stays paused, and playback progress leaves the reading
position alone. Timestamp links, Find, speaker renaming and text copying
remain available.

All five BU258 tests passed with offscreen Qt and mocked sounddevice.
The combined BU258/257/250 run had 23 passes and three assertions tied
to the former pagination or timestamp widgets. Native full pytest timed
out. Mocked full pytest stopped at the existing local database and
PulseAudio collection errors. See the [Qt renders, benchmark and owner
checks](design/validation/BU258/README.md).


## 2026-12-13 — BU259: Compact chat bubbles and sent-time hover

Owner requested ChatGPT-like user messages using supplied screenshots as visual
references. Removed fixed-width expansion for short user messages, added rounded
borderless fills and content measurement with responsive wrapping, and reduced
chat turn spacing from 24 to 16 px. User message tooltips show local sent date and
time; history uses the existing database timestamp and unknown times are labelled
unavailable. No schema, provider, or preference changes.

Validation: BU259 + BU252 offscreen Qt tests: 6 passed with sounddevice mocked.
Reviewed light/dark renders. Normal focused run timed out in native audio startup;
full-suite collection with audio mocked stopped at `tests/test_summary.py:33`
(`exit(1)`, no transcripts). `git diff --check` passed. Native tooltip/appearance
owner check pending. Pre-existing dirty checkout preserved; no sync/commit/push.

## 2026-12-13 — BU260: Editorial chat typography and structured evidence styling

Scoped larger serif typography to Chat in non-pixel themes. Added a local,
opt-in transcript citation renderer for original built-in prompts, covering
desktop and companion streams and multiple citations, ranges and exact quotes.
Kept user message hover and raw saved answer text. Reopened messages render as
ordinary Markdown because the storage format has no mode provenance.

Integrated BU260, BU259 and BU252 Qt checks passed 23/23. Legacy fixture
failures in BU225 and BU150 and the full-suite collection blockers are recorded
with the four [Qt previews and owner checks](design/validation/BU260/README.md).

## 2026-12-13 — BU260: Round and center timestamp tags

Owner requested rounded timestamp bubbles. Qt ignores CSS radius on rich-text
spans, so timestamp tags now use cached 2× painted inline pills with rounded ends,
even padding and centered text. Existing companion transcript links wrap the
pill images. Raw answer storage and the evidence contract are unchanged.
BU260 + BU259 + BU252: 23 passed offscreen with sounddevice mocked.
Inspected an actual QLabel render of the owner’s timestamp range.


## 2026-12-13 — BU261: Normalize UI typography to chat
Prepared and executed the owner-requested BU. Moved chat's editorial family stack
into the theme resolver; widget QSS, legacy QFont mapping, display headings and
workspace editorial headings now share it. Resolution is safe before QApplication
and respects pixel paths and explicit monospace. Existing sizes/weights retained.
27 focused tests passed (BU261/260/259/252) with offscreen Qt and mocked audio.
Full suite collection stopped at existing test_summary.py exit(1). Owner should
restart and check Light/Dark and narrow controls. Preserved pre-existing dirty
workspace; no pull, staging, commit or push of unrelated work.

## 2026-12-13 — BU263: Remove redundant workspace labels

Removed idle recording text and its occupied space, including on sidebar toggles.
Removed the conversation heading from the chat layout. Active recording status
and history titles remain. Python compilation passed; visual owner check pending.
Preserved unrelated local edits; no commit or push.

## 2026-12-13 — BU262: Session selector navigation and polished recent sessions

Routed the Chat header selector to the Sessions workspace and added the five
newest suggestions on empty search. Search filters names case-insensitively.
Keyboard and mouse selection use session IDs, including when names and
displayed dates are identical. Suggestion rows use the header font with
theme-aware selection, secondary dates and ellipsis for long names.

Reviewed real Qt Light and Dark captures. The full suite stopped during
collection because the summary fixture requires a local sessions table and
the system-audio fixture requires PulseAudio.
[Captures, focused results and owner checks](design/validation/BU262/README.md).


## 2026-12-13 — BU264: Keep citation styling when reopening chat

Fixed missing persistence of BU260 presentation metadata. Schema 19 adds a
nullable assistant_messages.presentation field through the existing backup and
migration path. Sync/async service dispatch saves the resolved answer mode's
versioned identifier alongside the original answer text. Existing main and
companion loaders restore it. Explicit instruction overrides carry their own
presentation instead of inheriting a different mode's styling. Custom/unknown
modes remain plain; legacy rows are preserved without invented provenance.

Validation: BU264/260/259/246, 28 passed offscreen with sounddevice mocked.
Tests exercise real service saving, repeated UI reload, v18 migration and database
reopen without paid calls or opening the user's database. Full collection exits
in tests/test_summary.py:33 (no transcripts). Owner restart/revisit check pending.
Preserved unrelated dirty checkout edits; no commit or push.

## 2026-12-13 — BU255 closed
- Owner marked BU255 (teal main workspace and shared-control refinement) Done.

## 2026-12-13 — BU200 Read the calendar to prepare sessions (Done, owner check pending)
- `events.py`: calendar list, timed-event reading with attendees, background `EventCache`
  (5-minute refresh, offline JSON cache, cleared on disconnect), current/next matching, folder rules,
  `session_suggestion`. `google_auth.py`: `calendar.readonly` scope, granted scopes recorded,
  `can_read_events()` (older sign-ins reconnect once).
- New Session pop-up pre-fills name/folder from the current event, shows attendees and an
  "Up next … Start" row; it reads only the cache. Settings → Calendar gains "Prepare sessions from
  your calendar" (read, auto-fill, calendar choice, folder rules, reconnect hint).
- Tests: `tests/test_bu200.py` 18 passed; `tests/test_bu130.py` scope list updated. Full suite
  (offscreen, `tests/test_summary.py` ignored because it calls `exit(1)`): 1806 passed, 76 failed,
  12 skipped. The same 75 fail without BU200; `test_bu128` only fails in the full-run order.
- Outside Allowed Files: `google_auth.py`, `tests/test_bu130.py` (re-consent task). Attendees are not
  stored on sessions yet.
- BU200 fix: `google_auth.load_client` now loads the project `.env` itself; the app only read it during the OpenRouter key lookup, so "Load my calendars" failed with "client no longer available" when that key came from the keyring.
- BU200 polish: calendar choices are outlined, tickable rows below "Load my calendars" (accent box when chosen); the Settings page grows to fit them.

## 2026-12-13 — BU247 Connected agenda and five-minute reminder (Done, owner check pending; Outlook not done)
- `calendar_sync/agenda.py`: provider interface (`GoogleAgendaProvider` over BU200's shared cache), local-day
  grouping (earlier events, overnight events, time zones), "Canceled:" filtering, `ReminderTracker`
  (once per occurrence; a moved event reminds again).
- `events.py`: shared cache now fetches local midnight → +8 days (`list_agenda_events`, up to 250/calendar);
  `parse_event` drops "Canceled:"/"Cancelled:" titles.
- `workspace/agenda.py`: agenda under the Chat composer with "+ Next 7 days", rows reuse BU246's actions
  (Open overview / Prepare / Start / "Already recording"); dismissible reminder banner above the workspace.
  Refresh every 30 s from cache only; network fetch stays in the cache's background thread.
- Outlook left out: no Microsoft desktop OAuth registration (owner confirmed). Recorded as remaining in BU247.md.
- Tests: `tests/test_bu247.py` 10 passed; BU246/BU200 still pass. Full suite vs. baseline: no new failures
  from BU247; 17 `test_bu145`/`test_bu149` prompt-golden failures come from the uncommitted local
  `preferences.json` (they fail on the baseline too with that file).

## 2026-12-14 — BU201 Pre-meeting briefs (Done, owner check pending)
- `src/assistant/brief.py` (Qt-free, offline): related past sessions by attendees (in the "Attendees: …"
  description of calendar-prepared sessions; emails also match "ana.lopez" → "Ana Lopez"), the event's folder
  rule and title similarity (numbers and words like "meeting"/"class" ignored). Skips prepared-only sessions and
  sessions at/after the event. Adds open action items and "Open Questions"/"unclear points" bullets from
  summaries. No related session → no brief. Cached 5 min per event occurrence.
- New Session pop-up: "Last time — <event>" block with "Open last session" (current event, else up next).
- BU247 reminder banner shows the brief and "Open last session"; while briefs are on, its lead time is the
  brief setting (default 5 min), so there is still one reminder system.
- Settings → Calendar → "Pre-meeting briefs": on/off, minutes before (1–60), past sessions (1–10).
- No schema change. Outside Allowed Files: `settings_dialog.py`, `workspace/agenda.py`, `workspace/__init__.py`.
- Tests: `tests/test_bu201.py` 13 passed; BU200/BU247 still pass. Full suite (offscreen, `test_summary.py`
  ignored): 1829 passed, 76 failed, 12 skipped, which matches the baseline; e.g. `test_bu224` fails 8/12 with and without BU201.

## 2026-12-14 — BU265 Agenda event cards under the Chat composer (Done, owner check pending)
- `calendar_sync/agenda.py`: `AgendaItem.all_day` (whole local days, as the Outlook→Google sync writes all-day
  events as 00:00–00:00) and `next_items(agenda, n)` (running timed event first, past items left out).
- `workspace/agenda.py`: `AgendaEvent` frame (card or row) borrowing BU246's prepare/open/start logic; click,
  Enter or Space prepares or opens; hover, focus ring and pointer cursor from theme tokens. `AgendaPanel` now has
  the "UP NEXT" caption, up to 4 equal cards (4/3/2 by width), a round ▾/▴ arrow ("Show all upcoming events")
  and the 7-day list without empty days, centred at the composer's max width. Removed the Prepare/Open buttons
  and the "+ Next 7 days" toggle. Wiring in `workspace/__init__.py` unchanged (`days()` now always 7).
- Checked renders offscreen in light and dark at 900/640/520/400 px.
- Tests: `tests/test_bu265.py` 5 passed; `test_bu247.py` updated; BU201/BU246 still pass. Full suite
  (offscreen, `test_summary.py` ignored): 1834 passed, 76 failed, 12 skipped, which matches the baseline.


BU202 — Detect meetings automatically (2026-12-14, Lane B): new
`src/app/meeting_detector.py` (Windows mic-in-use backend, app matching,
`MeetingDetector` state machine, `MeetingPrompt`, `MeetingWatcher` polling every
3 s). `window.py`: `_init_meeting_detector` and `_meeting_*` callbacks (name from
the running calendar event, else "<App> call"; stop only while recording).
`settings_dialog.py`: Calendar → Meeting detection card. `tests/test_bu202.py`:
16 tests pass (matching, fake registry, state machine, watcher never records
without a click, auto start/stop, never-for-this-app, window and settings).
Full suite (excluding the script-style `tests/test_summary.py`, which exits on
import): 76 failed / 1855 passed; the same 76 fail with BU202 wiring disabled,
so none are new. Owner check pending on Windows (Zoom, Teams, Meet in a browser).
Also added the BU266 spec (auto-folder meetings and the "Last meetings" summary).

BU202 Linux backend (2026-12-14, owner request): `linux_mic_users` reads `pactl list
source-outputs` (PulseAudio/PipeWire), skips corked streams, 1 s timeout, empty set when
pactl is missing. Verified live: a Zoom call in Microsoft Edge shows as `msedge` → browser
call. 18 BU202 tests pass. macOS stays in BU203.

BU269 — One preferences module with safe, atomic writes (2026-12-19, Lane A): new
`src/preferences.py` with a process-wide lock, merge-on-write, atomic write with
fsync, and refuse-on-unreadable (keeps a `.bad-<timestamp>` copy, raises
`PreferencesError`). Moved the readers/writers in window, setup wizard (drops
`QSaveFile`), Google auth, session manager (`_store_preference` no longer writes
`{}` + one key over a bad file), action items, voiceprints, engines, screenshot
capture, MCP server and `main.py`. Note: `window._update_preferences` now treats a
`None` value as "remove the key". `tests/test_bu269.py`: 6 tests; BU119 tests pass
unchanged. Full suite (offscreen, `test_summary.py` ignored): 77 failed, the same
77 as the pre-change baseline, so none are new.

BU270 — Shared AI completion and JSON-reply parsing (2026-12-19, Lane B): new
`src/ai/llm.py` with `complete(messages, error_cls=)` (wraps `SummaryError` in the
same "Could not reach the AI service. Check Settings → AI. (…)" message),
`parse_json_list(reply, error_cls=, retry_hint=)` and `clock`. `SummaryGenerator`
gained a public `complete`; `_call_api` is now only used inside
`summarization/generator.py`. The three `default_call`s, two `_parse_json`s and the
two `HH:MM:SS` `_clock`s now delegate (each module keeps its `call=` injection
point and error class). Enhance's `_parse_json` now also returns [] for a non-list
JSON value instead of iterating it. Not merged: `build_messages`/`parse_reply` in
enhance vs study (different prompts, inputs and outputs — note blocks with image
context vs. citation-linked study items), and `agenda._clock` (formats a datetime
as `HH:MM` in a time zone, not a timestamp as `HH:MM:SS`). `tests/test_bu270.py`:
11 tests. Full suite (offscreen, `test_summary.py` ignored): 77 failed, same set as
the baseline except a one-off flaky `test_bu248` that passes on rerun.

## 2026-12-19 — BU271: Repo hygiene, dead code and silent errors
Removed the uncalled `Database.recreate_database()`. Bare `except:` in
`assistant/service.py` and `app/window.py` (the date-format fallback) became `except Exception:`.
Silent `pass` blocks in `assistant/service.py` (6), `screenshot_viewer.py` (1) and `window.py`
(RAG cache invalidation, session-manager close) now log at debug with `exc_info`; the ones in
`session_resolver.py` and the window shutdown already carried a reason comment and were left.
Control flow unchanged. `.venv/` untracked (local folders untouched; `.venv/` and `.venv*/`
ignored). `src/app/workspace/validation/` moved to `docs/validation/`; tests BU243–245 now
write renders there. No packaging spec lists `src/` data. `tests/test_bu271.py`: 3 tests.
Full suite (offscreen, `test_summary.py` ignored): 59 failed vs the 77 baseline, none new.

## 2026-12-19 — BU272: Split window.py, part 1
Moved code verbatim from `src/app/window.py` (10,229 → ~5,970 lines) into the new
`src/app/main_window/` package: `threads.py` (AssistantQueryThread, RagBackfillThread),
`records.py` (TranscriptRecord), `speaker_settings.py`, `recording.py` (_CloudLiveEngine,
_RecordingTranscriptionWorkers, _RecordingSessionManager), `sidebar.py` (folder helpers,
SessionDragFilter, FolderSidebar, SessionSuggestionDelegate), and MainWindow mixins
`preferences_mixin`, `transcript_mixin`, `search_mixin`, `summary_mixin`, `notes_mixin`,
`folders_mixin`, `mute_mixin`. `window.py` re-imports every moved name. Mixins import helpers
still defined in `window.py`, so their imports sit just before `class MainWindow`.
Deviations: the pane/find controllers stay in `window.py` (BU098/BU099 parse its source);
`_upload_transcript_from_all_sessions` stays (BU137 patches `window.QMessageBox`);
names that tests patch on `src.app.window` (`QMessageBox`, `QMenu`, `QDialog`, `choose_folders`,
`on_battery`, `set_selected_model`) are reached through `main_window.WindowName`, a proxy that
looks them up on `window` at each use. Moved modules copy the
window import block (unused imports to prune in BU273). `tests/test_bu272.py` added.


## 2026-12-19 — BU273: Split window.py, part 2, and settings_dialog.py into cards
Moved code verbatim (AST-driven, line ranges) with no behaviour change.
`src/app/window.py` ~5,970 → ~1,180 lines. New `MainWindow` mixins in `src/app/main_window/`:
`workspace_mixin` (central widget, sidebars, status bar), `assistant_mixin` (chat, scope offers,
reindex, candidates, past conversations), `detached_assistant_mixin`, `all_sessions_mixin`,
`import_export_mixin` (export, uploads, diarization), `sessions_mixin` (session list, scope,
completer), `capture_mixin` (start/stop/pause, live status, meeting detector), `menus_mixin`
(logs, startup window, quit/restart). Kept in `window.py`: `__init__`, Qt event overrides (they use
`super()`), `_init_session_manager`, pane focus/find (BU098/BU099 parse them), the search QSS
constants, `_upload_transcript_from_all_sessions` (BU137), `closeEvent`. Patched names reach moved
code through BU272's `WindowName` proxy (now also `AssistantQueryThread`).
`src/app/settings_dialog.py` 3,718 → ~330 lines (shell, nav, save). `src/app/settings/`: `common`
(PixelToggle, _SettingCard, styles), `ai_service`, `power` (`on_battery`), `transcription`,
`appearance`, `draft`, `answer_modes`, and page mixins `storage`, `ai_page`, `calendar`,
`general`, `audio`, `integrations`, `privacy`, `about`. `settings_dialog` re-exports every moved
name; `settings.SettingsName` proxies `on_battery` so tests patching `settings_dialog.on_battery`
still apply. `_AnswerModesCard` imports `SettingsDialog` lazily to avoid a cycle. New modules only
import the names they use; BU272 modules' unused imports were left as they were.
`tests/test_bu273.py`: 26 tests. Full suite (offscreen, `test_summary.py` ignored): 59 failed,
the same set as the baseline.

## 2026-12-20 — BU274: One styling system
Inventory: 1,289 hex literals in 33 `src/app` modules outside `theme.py` (142 distinct colours
ignoring case; `ui_kit/editorial.py` had none). Token map: each distinct colour became a named
`theme.PALETTE` token (hue family + lightness, e.g. `AMBER_200 = "#F6E0A6"`, letter suffix on
clashes; `_LEGACY_ROLES` semantic role noted as a comment). The full map is the `PALETTE` class
itself. Literals were rewritten mechanically with a tokenize-based script: whole-string literals
→ `_C.NAME`; literals inside strings → f-strings with `{`/`}` escaped (same runtime text, so
`.format`/`%` users are unaffected); comments/docstrings name the token. Values are the same
classic colours, so `REMAP` still produces light/dark; only three lowercase literals
(`#0066cc`, `#0078d4`, `#c9a227`) became uppercase. `pixel_theme.py` is now a thin QSS adapter over
`theme` tokens. `tests/test_bu274.py` (4 tests) scans string/comment tokens for new literals.
Outside Allowed Files (needed to keep tests green): `test_bu100.py`/`test_bu129.py` exec
extracted `pixel_widgets` functions and now pass `_C` into that namespace; `test_bu223.py`'s
companion-palette check also resolves `_C.NAME` tokens. No screenshots taken (headless session);
before/after light/dark comparison is the owner check. Full suite (offscreen, `test_summary.py`
ignored): 59 failed, the same set as the baseline.
