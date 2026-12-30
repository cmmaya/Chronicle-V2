# BU257 Transcript validation

## Launcher checkout

The desktop entry runs `/home/moncho/work/app-projects/chronicle/.venv312/bin/python
-m src.main` with the main Chronicle checkout as its working directory. At
`871d9da`, that checkout had no docked player. It now includes BU250’s shared
player (`8fff9c6`) and repairs `c229437` and `79119c4`. The install kept the
local BU255 styling, BU256 provider edits, environment, preferences and session
data. A launcher-only guard lets a pre-existing BU255 tab survive tests that
change the theme after constructing the widget.

## Qt captures

These are offscreen captures of the actual launcher checkout with its local
styling, using synthetic saved WAV recordings with silence and gaps.

| Main workspace | Expanded overview |
| --- | --- |
| [Light, narrow split](light-split.png) | [Light](light-expanded.png) |
| [Dark, single pane](dark-single.png) | [Dark, narrow](dark-expanded-narrow.png) |

[Loading](light-loading.png) and [missing audio](dark-missing-audio.png) show
persistent transport controls with the appropriate status. Additional exercised
states include paused/playing with simulated output, imported text, output error,
reopening the overview, and switching sessions.

## Performance

Intel Core 7 240H, 16 GB RAM, Linux, Qt offscreen, Light. The fixture contains
1,200 alternating-source transcript entries of about 225 characters each,
and 120 one-second 16 kHz mono WAV chunks spread across 11.6 hours. The
initial timing covers session selection, switching to Transcript and the first
Qt event flush. A 10 ms heartbeat tracks time between Qt callbacks. The resize
test runs ten widths from 840 to 1,020 pixels after the waveform is available.

| Measurement | Before, BU250 `8fff9c6` plus spec/claim | After `79119c4` |
| --- | ---: | ---: |
| Session selection through first Transcript event flush | 9,088.9 ms | 95.1 ms |
| Largest initial heartbeat interval | 9,076.1 ms | 94.8 ms |
| Audio waveform available | 10,025.5 ms | 126.1 ms |
| Largest heartbeat interval after initial flush | 2,824.5 ms | 28.1 ms |
| Slowest resize event flush | 1,904.0 ms | 16.8 ms |
| Live transcript row widgets | 1,200 | 12 |
| Whole pytest process user CPU | 29.53 s | 1.25 s |
| Whole pytest process peak RSS | 366,000 KiB | 168,256 KiB |

The fixture’s in-memory manager loads synchronously, so the repaired number
includes reading and preparing all entries. The desktop routes saved history
through its background job queue. Before the repair, constructing and polishing
every row delayed the first Qt pass. Resizing also recalculated reading widths
and wrapped text for the complete session. After the repair, only the displayed
page has row widgets. Expanded Transcript limits the size of each HTML document.

[Benchmark source](benchmark_transcript.py). Run from either checkout with
`QT_QPA_PLATFORM=offscreen`, `PYTHONPATH=.:tests`, and the benchmark path as
the pytest target. For a machine without native audio, preload a
`unittest.mock.MagicMock` in `sys.modules["sounddevice"]` before invoking
`pytest.main`. No output stream is opened by the benchmark.

## Regression tests

- Independent clone, BU257/250/243/253/254 with mocked sounddevice and offscreen Qt.
  **39 passed, 2 skipped.**
- Launcher checkout including the local BU255/256 tests. **50 passed, 3 skipped.**
- Full native pytest produced no result before the 120-second timeout, consistent
  with the native BU250 run. The native launcher command with an isolated data
  directory also produced no window or diagnostic output before its timeout.
- The sounddevice-mocked full run reproduced the two BU250 collection errors.
  `test_summary.py` expects a populated local database, and
  `test_system_audio.py` requires a ready PulseAudio server. A supplementary
  run omitting those modules reported additional failures and timed out before
  a summary, so the full suite could not establish regression parity.

## Owner check

1. Restart from the normal Chronicle launcher. Select a long saved session
   and open the main Transcript. Play, pause, seek across a gap, change speed,
   and listen for both microphone and system audio.
2. Resize and drag panes while audio is loading and playing. Select text, then
   release and move over the toolbar and splitter. Repeat after cancelling a
   drag with Escape. Confirm each area has its expected cursor.
3. Open Transcript from the session overview. Go back, reopen, then switch to
   another recording. Confirm the waveform follows the selected session.
4. Start a fresh recording. Confirm saved playback yields to capture and new
   transcription continues while navigating and resizing.
