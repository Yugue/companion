"""
Voice Recognition Module - Unified interface for speech-to-text

Supports two engines:
1. Apple Speech (primary) - On-device SFSpeechRecognizer via Swift CLI
2. Whisper (fallback) - whisper.cpp with Metal acceleration

The module automatically selects the best available engine.
"""

import sys
from pathlib import Path
from typing import Callable, Optional, List

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

# Try to import Apple Speech
try:
    from .apple_speech_stream import AppleSpeechRecognizer, is_apple_speech_available
    APPLE_SPEECH_AVAILABLE = is_apple_speech_available()
except ImportError:
    APPLE_SPEECH_AVAILABLE = False
    AppleSpeechRecognizer = None

# Try to import Whisper
try:
    from .voice_stream_realtime import RealTimeRecognizer, PYAUDIO_AVAILABLE
    WHISPER_AVAILABLE = PYAUDIO_AVAILABLE
except ImportError:
    WHISPER_AVAILABLE = False
    RealTimeRecognizer = None
    PYAUDIO_AVAILABLE = False


def get_speech_engine_info() -> dict:
    """Get information about available speech engines."""
    return {
        "apple_speech": {
            "available": APPLE_SPEECH_AVAILABLE,
            "description": "Apple SFSpeechRecognizer (on-device)"
        },
        "whisper": {
            "available": WHISPER_AVAILABLE,
            "description": "Whisper.cpp with Metal acceleration"
        },
        "preferred": "apple_speech" if APPLE_SPEECH_AVAILABLE else ("whisper" if WHISPER_AVAILABLE else None)
    }


class StreamingRecognizer:
    """
    High-performance streaming voice recognizer with cumulative sentence display.

    Automatically selects the best available engine:
    1. Apple Speech - On-device, low latency, built-in noise reduction
    2. Whisper - Fallback with Metal acceleration

    The interface is consistent regardless of which engine is used.
    """

    def __init__(self, model_size: str = "tiny", engine: Optional[str] = None,
                 locale: str = "en-US", vocabulary: Optional[List[str]] = None,
                 on_device_only: bool = True):
        """
        Initialize streaming recognizer.

        Args:
            model_size: Whisper model size (only used for Whisper engine)
            engine: Force specific engine ("apple_speech" or "whisper"). Auto-selects if None.
            locale: Language locale for Apple Speech (e.g., "en-US")
            vocabulary: Custom vocabulary words for Apple Speech
            on_device_only: If True, force on-device recognition (faster, private).
                           If False, allow cloud fallback (may be more accurate).
        """
        self.engine_name = None
        self.recognizer = None
        self.on_device_only = on_device_only

        # Auto-select or use specified engine
        if engine == "apple_speech" or (engine is None and APPLE_SPEECH_AVAILABLE):
            if APPLE_SPEECH_AVAILABLE:
                self._init_apple_speech(locale, vocabulary, on_device_only)
            elif engine == "apple_speech":
                raise RuntimeError("Apple Speech requested but not available")

        if self.recognizer is None:
            if engine == "whisper" or (engine is None and WHISPER_AVAILABLE):
                if WHISPER_AVAILABLE:
                    self._init_whisper(model_size)
                elif engine == "whisper":
                    raise RuntimeError("Whisper requested but not available")

        if self.recognizer is None:
            raise RuntimeError("No speech recognition engine available")

    def _init_apple_speech(self, locale: str, vocabulary: Optional[List[str]], on_device_only: bool):
        """Initialize Apple Speech engine."""
        self.recognizer = AppleSpeechRecognizer(locale=locale, vocabulary=vocabulary,
                                                 on_device_only=on_device_only)
        self.engine_name = "apple_speech"

    def _init_whisper(self, model_size: str):
        """Initialize Whisper engine."""
        self.recognizer = RealTimeRecognizer(model_size=model_size)
        self.engine_name = "whisper"
        print(f"🎙️ Using Whisper ({model_size})")

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """
        Start streaming recognition with real-time feedback.

        Args:
            callback: Function(text, is_final) called with transcription updates
                     text: The cumulative sentence being built
                     is_final: True when sentence is complete, False for streaming updates
        """
        self.recognizer.start_streaming(callback=callback)

    def stop_streaming(self):
        """Stop streaming recognition."""
        self.recognizer.stop_streaming()

    def get_full_transcript(self) -> str:
        """Get the complete transcript of all recognized sentences."""
        return self.recognizer.get_full_transcript()

    def get_sentences(self) -> List[str]:
        """Return list of finalized sentence segments."""
        return self.recognizer.get_sentences()

    def shutdown(self):
        """Release native resources."""
        if hasattr(self.recognizer, "shutdown"):
            self.recognizer.shutdown()


# Re-export PYAUDIO_AVAILABLE for backward compatibility
__all__ = ['StreamingRecognizer', 'PYAUDIO_AVAILABLE', 'APPLE_SPEECH_AVAILABLE',
           'get_speech_engine_info']
