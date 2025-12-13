#!/usr/bin/env python3
"""
Essential voice-recognition tests.
Focused on real workflow behavior with minimal mocking.
"""
import sys
import types
import unittest
from unittest import mock

# Stub google.generativeai to avoid heavy dependency imports
if 'google' not in sys.modules:
    sys.modules['google'] = types.ModuleType('google')
if 'google.generativeai' not in sys.modules:
    sys.modules['google.generativeai'] = mock.MagicMock()
if 'dotenv' not in sys.modules:
    dotenv_module = types.ModuleType('dotenv')
    dotenv_module.load_dotenv = lambda *args, **kwargs: None
    sys.modules['dotenv'] = dotenv_module


class FakeRealTimeRecognizer:
    """Fake recognizer for testing."""
    def __init__(self, model_size="base"):
        self.model_size = model_size
        self.started = False
        self.stopped = False

    def start_streaming(self, callback):
        self.started = True
        callback("💬 Hello wor", False)
        callback("Hello world", True)

    def stop_streaming(self):
        self.stopped = True

    def get_full_transcript(self):
        return "Hello world"

    def get_sentences(self):
        return ["Hello world"]

    def shutdown(self):
        pass


class StreamingRecognizerIntegrationTests(unittest.TestCase):
    """Validate StreamingRecognizer plumbing end-to-end."""

    def test_streaming_flow_collects_transcript(self):
        """Real-time recognizer events propagate through StreamingRecognizer."""
        # Patch both Apple Speech and Whisper availability
        with mock.patch('voice_recognition.voice_recognition.APPLE_SPEECH_AVAILABLE', False), \
             mock.patch('voice_recognition.voice_recognition.WHISPER_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.RealTimeRecognizer', FakeRealTimeRecognizer):

            # Import after patching
            from voice_recognition.voice_recognition import StreamingRecognizer

            events = []
            recognizer = StreamingRecognizer(model_size="base", engine="whisper")
            recognizer.start_streaming(lambda text, final: events.append((text, final)))
            recognizer.stop_streaming()

            self.assertIn(("Hello world", True), events)
            self.assertEqual(recognizer.get_full_transcript(), "Hello world")
            self.assertEqual(recognizer.get_sentences(), ["Hello world"])


class FakeAppleSpeechRecognizer:
    """Fake Apple Speech recognizer for testing."""
    def __init__(self, locale="en-US", vocabulary=None, on_device_only=True):
        self.locale = locale
        self.vocabulary = vocabulary or []
        self.on_device_only = on_device_only
        self.started = False
        self.stopped = False
        self.transcript_buffer = []

    def start_streaming(self, callback):
        self.started = True
        callback("💬 Testing", False)
        callback("Testing Apple Speech", True)
        self.transcript_buffer.append("Testing Apple Speech")

    def stop_streaming(self):
        self.stopped = True

    def get_full_transcript(self):
        return " ".join(self.transcript_buffer)

    def get_sentences(self):
        return list(self.transcript_buffer)

    def shutdown(self):
        pass


class AppleSpeechIntegrationTests(unittest.TestCase):
    """Validate Apple Speech recognizer integration."""

    def test_apple_speech_streaming_flow(self):
        """Apple Speech recognizer events propagate correctly."""
        # Patch to use Apple Speech
        with mock.patch('voice_recognition.voice_recognition.APPLE_SPEECH_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.WHISPER_AVAILABLE', False), \
             mock.patch('voice_recognition.voice_recognition.AppleSpeechRecognizer', FakeAppleSpeechRecognizer):

            from voice_recognition.voice_recognition import StreamingRecognizer

            events = []
            recognizer = StreamingRecognizer(engine="apple_speech", locale="en-US")
            recognizer.start_streaming(lambda text, final: events.append((text, final)))
            recognizer.stop_streaming()

            self.assertIn(("Testing Apple Speech", True), events)
            self.assertEqual(recognizer.get_full_transcript(), "Testing Apple Speech")


class WorkflowVoiceRecognitionTests(unittest.TestCase):
    """Exercise the production voice workflow with a stub recognizer."""

    def test_voice_workflow_completes_with_transcript(self):
        """Workflow stops on silence and records summary."""

        class StubRecognizer:
            def __init__(self):
                self.started = False
                self.stopped = False
                self.full_text = "The quick brown fox."

            def start_streaming(self, callback):
                self.started = True
                callback("💬 The quick", False)
                callback(self.full_text, True)

            def stop_streaming(self):
                self.stopped = True

            def get_full_transcript(self):
                return self.full_text

            def get_sentences(self):
                return [self.full_text]

        with mock.patch('server.time.sleep', return_value=None):
            from server import WorkflowServer
            server = WorkflowServer()
            server.voice_recognizer = StubRecognizer()
            success = server.workflow_voice_recognition(auto_mode=False)

        self.assertTrue(success)
        self.assertTrue(server.voice_recognizer.started)
        self.assertTrue(server.voice_recognizer.stopped)
        self.assertIn('voice', server.workflow_times)
        sentences = server.voice_recognizer.get_sentences()
        self.assertEqual(sentences, ["The quick brown fox."])


class EngineSelectionTests(unittest.TestCase):
    """Test speech engine selection logic."""

    def test_auto_selects_apple_when_available(self):
        """Auto mode prefers Apple Speech when available."""
        with mock.patch('voice_recognition.voice_recognition.APPLE_SPEECH_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.WHISPER_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.AppleSpeechRecognizer', FakeAppleSpeechRecognizer):

            from voice_recognition.voice_recognition import StreamingRecognizer
            recognizer = StreamingRecognizer()
            self.assertEqual(recognizer.engine_name, "apple_speech")

    def test_auto_falls_back_to_whisper(self):
        """Auto mode falls back to Whisper when Apple Speech unavailable."""
        with mock.patch('voice_recognition.voice_recognition.APPLE_SPEECH_AVAILABLE', False), \
             mock.patch('voice_recognition.voice_recognition.WHISPER_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.RealTimeRecognizer', FakeRealTimeRecognizer):

            from voice_recognition.voice_recognition import StreamingRecognizer
            recognizer = StreamingRecognizer()
            self.assertEqual(recognizer.engine_name, "whisper")

    def test_forced_engine_selection(self):
        """Engine can be explicitly forced."""
        with mock.patch('voice_recognition.voice_recognition.APPLE_SPEECH_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.WHISPER_AVAILABLE', True), \
             mock.patch('voice_recognition.voice_recognition.RealTimeRecognizer', FakeRealTimeRecognizer):

            from voice_recognition.voice_recognition import StreamingRecognizer
            recognizer = StreamingRecognizer(engine="whisper")
            self.assertEqual(recognizer.engine_name, "whisper")


if __name__ == "__main__":
    unittest.main()
