#!/usr/bin/env python3
"""
Simple automated test for AudioRecorder functionality.
Tests the configuration and basic recording without requiring user input.
"""

import time
from tempfile import TemporaryDirectory
import logging
from pathlib import Path

import pytest

from src.audio.recorder import AudioRecorder

def test_recorder_config(tmp_path):
    """Test that the AudioRecorder has the correct configuration."""
    
    recorder = AudioRecorder(session_path=str(tmp_path))
    
    # Test default configuration
    assert recorder.device_index is None, f"Expected device_index to be None, got {recorder.device_index}"
    assert recorder.channels == 1, f"Expected 1 channel, got {recorder.channels}"
    assert recorder.sample_rate == 44100, f"Expected 44100 sample rate, got {recorder.sample_rate}"
    assert not recorder.is_recording, "Expected is_recording to be False initially"
    
    print("✓ AudioRecorder configuration test passed")

@pytest.mark.skip(reason="Requires a working microphone and a real recording")
def test_recorder_start_stop():
    """Test starting and stopping the recorder (brief test)."""
    
    test_dir = Path(__file__).parent / "test_output"
    test_dir.mkdir(exist_ok=True)
    recorder = AudioRecorder(session_path=str(test_dir))
    label = f"quick_test_{time.time_ns()}"
    
    try:
        # Start recording
        recorder.start_recording()
        assert recorder.is_recording, "Expected is_recording to be True after start"
        
        # Record for just 0.5 seconds (minimal test)
        time.sleep(0.5)
        
        # Stop recording
        recorder.stop_recording(label)
        test_file = next(recorder.audio_path.glob(f"*_{label}.wav"), None)
        assert not recorder.is_recording, "Expected is_recording to be False after stop"
        
        # Check file was created
        assert test_file is not None, "Expected recording file to be created"
        
        # Check file has some content
        file_size = test_file.stat().st_size
        assert file_size > 0, "Expected recording file to have content"
        
        print(f"✓ Recording test passed - created {file_size} byte file")
        
    except Exception as e:
        print(f"✗ Recording test failed: {e}")
        raise

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    print("Running AudioRecorder automated tests...")
    print("=" * 40)
    
    with TemporaryDirectory() as tmpdir:
        test_recorder_config(tmpdir)
    test_recorder_start_stop()
    
    print("=" * 40)
    print("🎉 All tests passed! AudioRecorder is working correctly.")
