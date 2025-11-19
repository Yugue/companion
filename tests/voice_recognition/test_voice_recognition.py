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

from voice_recognition.voice_recognition import StreamingRecognizer
from server import WorkflowServer


class StreamingRecognizerIntegrationTests(unittest.TestCase):
    """Validate StreamingRecognizer plumbing end-to-end."""

    def test_streaming_flow_collects_transcript(self):
        """Real-time recognizer events propagate through StreamingRecognizer."""

        class FakeRealTimeRecognizer:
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

        events = []
        with mock.patch('voice_recognition.voice_recognition.RealTimeRecognizer', FakeRealTimeRecognizer):
            recognizer = StreamingRecognizer(model_size="base")
            recognizer.start_streaming(lambda text, final: events.append((text, final)))
            recognizer.stop_streaming()

            self.assertIn(("Hello world", True), events)
            self.assertEqual(recognizer.get_full_transcript(), "Hello world")
            self.assertEqual(recognizer.get_sentences(), ["Hello world"])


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
            server = WorkflowServer()
            server.voice_recognizer = StubRecognizer()
            success = server.workflow_voice_recognition(auto_mode=False)

        self.assertTrue(success)
        self.assertTrue(server.voice_recognizer.started)
        self.assertTrue(server.voice_recognizer.stopped)
        self.assertIn('voice', server.workflow_times)
        sentences = server.voice_recognizer.get_sentences()
        self.assertEqual(sentences, ["The quick brown fox."])


if __name__ == "__main__":
    unittest.main()

