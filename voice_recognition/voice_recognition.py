"""
Voice Recognition Module using whisper.cpp with Metal acceleration
Clean, minimalistic implementation with real-time streaming
"""

import sys
from pathlib import Path
from typing import Callable

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import the real-time implementation
from .voice_stream_realtime import RealTimeRecognizer, PYAUDIO_AVAILABLE


class StreamingRecognizer:
    """
    High-performance streaming voice recognizer with cumulative sentence display
    Uses whisper.cpp with Metal acceleration for real-time transcription
    """

    def __init__(self, model_size: str = "tiny"):
        """
        Initialize streaming recognizer

        Args:
            model_size: Model to use (tiny recommended for best latency/quality balance)
        """
        self.recognizer = RealTimeRecognizer(model_size=model_size)
        print("🚀 Real-time voice recognition ready")

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """
        Start streaming recognition with real-time feedback

        Args:
            callback: Function(text, is_final) called with transcription updates
                     text: The cumulative sentence being built
                     is_final: True when sentence is complete, False for streaming updates
        """
        self.recognizer.start_streaming(callback=callback)

    def stop_streaming(self):
        """Stop streaming recognition"""
        self.recognizer.stop_streaming()

    def get_full_transcript(self) -> str:
        """Get the complete transcript of all recognized sentences"""
        return self.recognizer.get_full_transcript()

    def get_sentences(self):
        """Return list of finalized sentence segments"""
        return self.recognizer.get_sentences()

    def shutdown(self):
        """Release native resources."""
        if hasattr(self.recognizer, "shutdown"):
            self.recognizer.shutdown()


# Export for module
__all__ = ['StreamingRecognizer', 'PYAUDIO_AVAILABLE']