"""
Audio module for voice recognition - Unified interface

Supports multiple engines:
1. Apple Speech - On-device SFSpeechRecognizer (primary)
2. Whisper - whisper.cpp with Metal acceleration (fallback)

The module automatically selects the best available engine.
"""

from .voice_recognition import (
    StreamingRecognizer,
    PYAUDIO_AVAILABLE,
    APPLE_SPEECH_AVAILABLE,
    get_speech_engine_info
)

__all__ = [
    'StreamingRecognizer',
    'PYAUDIO_AVAILABLE',
    'APPLE_SPEECH_AVAILABLE',
    'get_speech_engine_info'
]
