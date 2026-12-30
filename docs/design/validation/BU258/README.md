# BU258 Transcript validation

## Qt captures

These offscreen renders show the actual widgets after seeking to the last
chunk. The docked reader is about 320 pixels wide and the expanded reader
about 450 pixels wide. Both render the complete selected chunk, including its
timestamp and wrapped body.

| Main workspace | Expanded from session overview |
| --- | --- |
| [Light](light-dock.png) | [Light](light-expanded.png) |
| [Dark](dark-dock.png) | [Dark](dark-expanded.png) |

Run `tests/test_bu258.py` with `QT_QPA_PLATFORM=offscreen` and point
`BU258_RENDER_DIR` at an existing directory to regenerate the captures.

## Responsiveness

The [BU257 benchmark](../BU257/benchmark_transcript.py) exercises 1,200 saved
entries and 120 sparse WAV chunks. In this run, the first Qt event flush took
37.6 ms, waveform readiness took 115.4 ms, and the largest post-open heartbeat
interval was 25.1 ms. The slowest resize event flush was 24.1 ms across ten
widths. The same fixture measured about 95 ms to first flush and 28 ms for
the largest post-open heartbeat interval in the recorded BU257 run.

The BU258 test seeks from the first block directly to entry 1,199 with at most
four rich-text documents loaded at the destination, including any retained
selection. It also exercises wheel scrolling from over the text, real mouse
drag selection and copy, Find and filters, a switch between sessions and a
timeline with original Opus audio plus a later resumed WAV.

## Test results

- Offscreen Qt with sounddevice mocked. BU258/257/250 had **23 passes and
  three failures**. Two BU257 tests require the removed page controls and
  one BU250 test locates the old docked timestamp tool button by widget type.
  BU258 exercises the replacement link, its recording guard, selection and
  copying, uninterrupted scrolling, and reopening the same expanded player.
  The earlier test files are outside the BU258 Allowed Files.
- Native full pytest timed out after 60 seconds without a summary. With
  sounddevice mocked, full test collection reproduced the known failures
  in `test_summary.py` (local database missing its sessions table) and
  `test_system_audio.py` (PulseAudio context unavailable).
- Physical audio output and desktop gesture behavior remain owner checks.

## Native desktop owner check

1. Launch the updated app and open a long saved session in the main
   Transcript. While paused, click near the waveform's end and confirm that
   the timestamped chunk is visible and highlighted. Try the arrow keys
   and click in a silent gap. Listen after pressing Play to confirm the audio
   starts at the selected position.
2. With playback running, wheel through the transcript, select and copy
   text, and drag the tab or resize the splitter. Confirm that ordinary
   playback leaves the reading position alone.
3. Repeat waveform seeking in the Transcript opened from the session
   overview. Check Light and Dark at a narrow width, then switch sessions
   and confirm that the previous highlight is gone.
