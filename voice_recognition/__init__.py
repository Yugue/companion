"""
Audio module for voice recognition using whisper.cpp with Metal acceleration
Clean, minimalistic implementation with real-time streaming
"""

from .voice_recognition import StreamingRecognizer, PYAUDIO_AVAILABLE

__all__ = ['StreamingRecognizer', 'PYAUDIO_AVAILABLE']