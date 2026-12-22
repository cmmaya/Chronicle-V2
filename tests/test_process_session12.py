#!/usr/bin/env python3
"""Transcribe a single audio file from session 12 and print the transcript.

Usage:
    python -m tests.test_process_session12
"""

from pathlib import Path

import pytest

from src.transcription.processor import TranscriptionProcessor
from src.transcription.parakeet import ModelLoadError


@pytest.mark.skip(reason="Requires session 12 audio and a local transcription model")
def test_process_session12():
    main()


def main():
    session_id = 12
    session_path = Path('sessions') / f'session_{session_id:03d}'

    # Use the configured transcription engine.
    processor = TranscriptionProcessor(str(session_path), db=None)

    # Ensure model is loaded
    try:
        processor.load_model()
    except ModelLoadError as e:
        print(f"ERROR: Failed to load any STT backend: {e}")
        print("Set up the configured transcription model and try again.")
        return
    except Exception as e:
        print(f"ERROR: Unexpected error while loading STT model: {e}")
        return

    # Target file relative to session path
    target_rel = Path('audio') / 'mic' / '20260526_140044_20260526_140053.wav'
    target_path = session_path / target_rel

    if not target_path.exists():
        print(f"Target file not found: {target_path}")
        return

    print(f"Transcribing file: {target_path}")
    try:
        text = processor.transcribe_audio(str(target_path))
        print('\n--- Transcript ---')
        print(text)
        print('--- End Transcript ---\n')
    except Exception as e:
        import traceback
        print(f"ERROR: Transcription failed: {repr(e)}")
        print(traceback.format_exc())


if __name__ == '__main__':
    main()
