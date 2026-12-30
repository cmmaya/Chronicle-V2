# Code map

Where each feature lives. Start here for work inside or outside a BU. Paths are relative to the repo
root; `tests/test_bu275.py` checks that every backticked path in this file exists. Update this file
when you add or move a module.

| Feature | Module(s) | Main class / function | Tests |
|---|---|---|---|
| App entry, paths, config | `src/main.py`, `src/paths.py`, `src/config.py` | `main` | `tests/test_bu271.py` |
| Main window | `src/app/window.py`, `src/app/main_window/` (mixins: `src/app/main_window/recording.py`, `src/app/main_window/sessions_mixin.py`, …) | `MainWindow` | `tests/test_bu272.py`, `tests/test_bu273.py` |
| Recording (mic + system audio) | `src/audio_capture/core.py`, `src/audio_capture/system_recorder.py`, `src/audio/recorder.py`, `src/audio/devices.py` | `DualSourceChunkedRecorder`, `ChunkedAudioRecorder`, `SystemAudioRecorder` | `tests/test_recording.py`, `tests/test_system_recorder_resilience.py` |
| Session lifecycle | `src/app/session_manager.py`, `src/app/session.py`, `src/app/timeline.py` | `SessionManager`, `Session` | `tests/test_session_manager_lifecycle.py` |
| Audio import, playback, compression | `src/audio/importer.py`, `src/audio/playback.py`, `src/audio/compactor.py`, `src/audio/session_audio.py` | `decode_audio_file`, `split_at_pauses` | `tests/test_bu172.py`, `tests/test_bu250.py` |
| Transcription (live + batch) | `src/transcription/live.py`, `src/transcription/worker.py`, `src/transcription/processor.py`, `src/transcription/parakeet.py` | `LiveTranscriber`, `TranscriptionWorker`, `TranscriptionProcessor`, `get_shared_engine` | `tests/test_live_transcriber.py`, `tests/test_transcription_worker.py` |
| Transcription engines (local/cloud) | `src/transcription/engines.py`, `src/transcription/cloud_engines.py`, `src/hardware.py`, `src/model_manager.py` | `LanguageHintEngine`, cloud engine classes | `tests/test_bu178.py`, `tests/test_bu181.py` |
| Diarization and voices | `src/diarization/engine.py`, `src/diarization/job.py`, `src/diarization/voiceprints.py` | `diarize_session`, `transcribe_turns`, `suggest_known_voices` | `tests/test_bu162.py`, `tests/test_bu166.py`, `tests/test_bu197.py` |
| Summaries and templates | `src/summarization/generator.py`, `src/summarization/templates.py`, `src/app/templates_dialog.py`, `src/app/main_window/summary_mixin.py` | `SummaryGenerator`, `SummaryTemplate`, `Section` | `tests/test_summary.py`, `tests/test_bu231.py` |
| Enhance notes, notepad | `src/summarization/enhance.py`, `src/app/notepad.py`, `src/app/markdown_editor.py`, `src/app/main_window/notes_mixin.py` | `build_messages` (enhance) | `tests/test_bu192.py`, `tests/test_notes_markdown.py` |
| Action items | `src/summarization/action_items.py`, `src/app/action_items_dialog.py` | `parse_items`, `resolve_due_date` | `tests/test_bu198.py` |
| Study mode | `src/study/generator.py`, `src/app/study_dialog.py` | `collect_sources` | `tests/test_bu199.py` |
| Assistant (chat) | `src/assistant/service.py`, `src/assistant/tools.py`, `src/assistant/session_resolver.py`, `src/assistant/answer_modes.py`, `src/app/main_window/assistant_mixin.py` | `AssistantAnswerService`, `AnswerResponse` | `tests/test_assistant_service.py`, `tests/test_assistant_tools.py` |
| RAG / retrieval | `src/rag/indexer.py`, `src/rag/router.py`, `src/rag/embeddings.py`, `src/assistant/rag_context_builder.py`, `src/assistant/context.py` | `index_session_content`, `route_sessions` | `tests/test_rag_indexer.py`, `tests/test_rag_retrieval.py`, `tests/test_rag_router.py` |
| Search and folders | `src/search/folders.py`, `src/app/main_window/search_mixin.py`, `src/app/main_window/folders_mixin.py`, `src/app/workspace/folder_scope.py` | folder search helpers | `tests/test_database_search.py`, `tests/test_bu190.py`, `tests/test_bu253.py` |
| Companion window | `src/app/companion/window.py`, `src/app/companion/chat_view.py`, `src/app/companion/transcript_view.py`, `src/app/companion/notes_view.py`, `src/app/companion/auto_answer.py` | `CompanionWindow` | `tests/test_bu223.py`, `tests/test_bu224.py`, `tests/test_bu225.py` |
| Workspace (chat home, docks, overview) | `src/app/workspace/docking.py`, `src/app/workspace/overview.py`, `src/app/workspace/sessions.py`, `src/app/workspace/transcript.py`, `src/app/main_window/workspace_mixin.py` | `DockWorkspace`, `ViewTabs` | `tests/test_bu242.py`, `tests/test_bu243.py`, `tests/test_bu245.py` |
| Calendar, agenda, briefs | `src/calendar_sync/events.py`, `src/calendar_sync/agenda.py`, `src/calendar_sync/google_auth.py`, `src/app/workspace/agenda.py`, `src/app/calendar_dialog.py`, `src/assistant/brief.py` | `create_event`, `AgendaPanel` | `tests/test_bu200.py`, `tests/test_bu201.py`, `tests/test_bu265.py` |
| Meeting detection | `src/app/meeting_detector.py` | meeting detector | `tests/test_bu202.py` |
| Screenshots | `src/screenshots/capture.py`, `src/screenshots/metadata.py`, `src/screenshots/search.py`, `src/screenshots/context_generator.py`, `src/app/screenshot_viewer.py`, `src/app/global_hotkey.py` | `ScreenshotCapture` | `tests/test_screenshots.py`, `tests/test_bu106.py` |
| Export | `src/export/exporter.py`, `src/app/main_window/import_export_mixin.py` | `SessionExport`, `load_session` | `tests/test_bu194.py` |
| MCP server (Claude Code / Codex) | `src/mcp_server/server.py`, `src/mcp_server/setup_snippets.py` | `ChronicleMcpServer` | `tests/test_bu187.py`, `tests/test_bu188.py` |
| Settings dialog | `src/app/settings_dialog.py`, `src/app/settings/` (one file per card/page) | `SettingsDialog` | `tests/test_bu273.py`, `tests/test_settings_wheel.py` |
| Storage (SQLite) | `src/storage/database.py`, `src/storage/models.py`, `src/storage/retention.py`, `src/storage/usage.py` | `Database` | `tests/test_database_perf.py`, `tests/test_database_rag.py` |
| Sync data model | `src/cloud/sync_model.py` | sync helpers | `tests/test_bu213.py` |
| Preferences (BU269) | `src/preferences.py`, `src/secrets.py`, `src/app/main_window/preferences_mixin.py` | `read`, `get` | `tests/test_bu269.py` |
| AI calls (BU270) | `src/ai/llm.py`, `src/ai/providers.py`, `src/assistant/openrouter_client.py` | `complete`, `parse_json_list`, `Provider` | `tests/test_bu270.py`, `tests/test_bu185.py` |
| Theme and styling (BU274) | `src/app/theme.py`, `src/app/pixel_theme.py`, `src/app/pixel_widgets.py`, `src/app/ui_kit/editorial.py` | `PALETTE`, `REMAP` | `tests/test_bu274.py` |
