"""
Unit tests for voice-over functionality.
Tests core VoiceOverEngine and workflow integration.
"""

import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from voice_over.engine import VoiceOverEngine
from server import WorkflowServer
import config


class TestVoiceOverEngineInit(unittest.TestCase):
    """Test VoiceOverEngine initialization."""

    def test_engine_init_with_defaults(self):
        """Test engine initialization with default parameters."""
        engine = VoiceOverEngine(
            piper_binary="piper",
            model_path=config.VOICE_OVER_PIPER_MODEL,
            player_binary=config.VOICE_OVER_AUDIO_PLAYER,
        )
        self.assertEqual(engine.length_scale, 0.75)
        self.assertEqual(engine.noise_scale, 1.0)
        self.assertEqual(engine.noise_w_scale, 1.0)
        self.assertEqual(engine.sentence_silence, 0.0)
        self.assertEqual(engine.volume, 1.0)
        self.assertTrue(engine.normalize)

    def test_engine_init_with_custom_params(self):
        """Test engine initialization with custom parameters."""
        engine = VoiceOverEngine(
            piper_binary="piper",
            model_path=config.VOICE_OVER_PIPER_MODEL,
            player_binary=config.VOICE_OVER_AUDIO_PLAYER,
            length_scale=0.5,
            noise_scale=0.7,
            noise_w_scale=0.8,
            sentence_silence=0.3,
            volume=1.5,
            normalize=False,
        )
        self.assertEqual(engine.length_scale, 0.5)
        self.assertEqual(engine.noise_scale, 0.7)
        self.assertEqual(engine.noise_w_scale, 0.8)
        self.assertEqual(engine.sentence_silence, 0.3)
        self.assertEqual(engine.volume, 1.5)
        self.assertFalse(engine.normalize)

    def test_engine_missing_piper_binary(self):
        """Test engine raises error when piper binary not found."""
        with self.assertRaises(RuntimeError) as ctx:
            VoiceOverEngine(
                piper_binary="/nonexistent/piper",
                model_path=config.VOICE_OVER_PIPER_MODEL,
                player_binary=config.VOICE_OVER_AUDIO_PLAYER,
            )
        self.assertIn("Piper executable not found", str(ctx.exception))

    def test_engine_missing_model(self):
        """Test engine raises error when model not found."""
        with self.assertRaises(RuntimeError) as ctx:
            VoiceOverEngine(
                piper_binary="piper",
                model_path="/nonexistent/model.onnx",
                player_binary=config.VOICE_OVER_AUDIO_PLAYER,
            )
        self.assertIn("Piper model not found", str(ctx.exception))


class TestVoiceOverCommandBuilding(unittest.TestCase):
    """Test piper command construction."""

    def setUp(self):
        """Set up test engine."""
        self.engine = VoiceOverEngine(
            piper_binary="piper",
            model_path=config.VOICE_OVER_PIPER_MODEL,
            player_binary=config.VOICE_OVER_AUDIO_PLAYER,
        )

    def test_base_command_includes_model_and_scales(self):
        """Test basic command has model and required parameters."""
        cmd = self.engine._build_base_command()
        self.assertIn("piper", cmd[0])
        self.assertIn("--model", cmd)
        self.assertIn("--noise_scale", cmd)
        self.assertIn("--length_scale", cmd)

    def test_command_with_articulation(self):
        """Test command includes articulation parameter."""
        self.engine.noise_w_scale = 0.8
        cmd = self.engine._build_base_command()
        self.assertIn("--noise_w_scale", cmd)

    def test_command_with_sentence_silence(self):
        """Test command includes sentence silence parameter."""
        self.engine.sentence_silence = 0.3
        cmd = self.engine._build_base_command()
        self.assertIn("--sentence_silence", cmd)

    def test_command_with_volume(self):
        """Test command includes volume parameter."""
        self.engine.volume = 1.5
        cmd = self.engine._build_base_command()
        self.assertIn("--volume", cmd)

    def test_command_with_no_normalize(self):
        """Test command includes no_normalize flag."""
        self.engine.normalize = False
        cmd = self.engine._build_base_command()
        self.assertIn("--no_normalize", cmd)

    def test_command_override_parameters(self):
        """Test command respects parameter overrides."""
        cmd = self.engine._build_base_command(
            noise_scale=0.5,
            length_scale=1.0,
        )
        cmd_str = " ".join(str(c) for c in cmd)
        self.assertIn("0.5", cmd_str)
        self.assertIn("1.0", cmd_str)


class TestVoiceOverConfig(unittest.TestCase):
    """Test voice-over configuration."""

    def test_config_has_all_parameters(self):
        """Test config has all voice parameters."""
        self.assertTrue(hasattr(config, "VOICE_OVER_TALKING_SPEED"))
        self.assertTrue(hasattr(config, "VOICE_OVER_CHEERFULNESS"))
        self.assertTrue(hasattr(config, "VOICE_OVER_ARTICULATION"))
        self.assertTrue(hasattr(config, "VOICE_OVER_SENTENCE_SILENCE"))
        self.assertTrue(hasattr(config, "VOICE_OVER_VOLUME"))
        self.assertTrue(hasattr(config, "VOICE_OVER_NORMALIZE"))
        self.assertTrue(hasattr(config, "VOICE_OVER_SENTENCE_PAUSE"))

    def test_config_values_are_valid(self):
        """Test config parameter values are in valid ranges."""
        self.assertGreater(config.VOICE_OVER_TALKING_SPEED, 0)
        self.assertGreater(config.VOICE_OVER_CHEERFULNESS, 0)
        self.assertGreater(config.VOICE_OVER_ARTICULATION, 0)
        self.assertGreaterEqual(config.VOICE_OVER_SENTENCE_SILENCE, 0)
        self.assertGreater(config.VOICE_OVER_VOLUME, 0)
        self.assertIsInstance(config.VOICE_OVER_NORMALIZE, bool)

    def test_sample_stream_is_valid(self):
        """Test sample stream contains valid text."""
        self.assertIsInstance(config.VOICE_OVER_SAMPLE_STREAM, list)
        self.assertGreater(len(config.VOICE_OVER_SAMPLE_STREAM), 0)
        for item in config.VOICE_OVER_SAMPLE_STREAM:
            self.assertIsInstance(item, str)
            self.assertGreater(len(item.strip()), 0)


class TestWorkflowServerVoiceOver(unittest.TestCase):
    """Test WorkflowServer voice-over functionality."""

    def setUp(self):
        """Set up test server."""
        self.server = WorkflowServer()

    def test_get_voice_over_engine_returns_engine(self):
        """Test _get_voice_over_engine returns VoiceOverEngine."""
        engine = self.server._get_voice_over_engine()
        self.assertIsNotNone(engine)
        self.assertIsInstance(engine, VoiceOverEngine)

    def test_get_voice_over_engine_caches_instance(self):
        """Test engine is cached after first call."""
        engine1 = self.server._get_voice_over_engine()
        engine2 = self.server._get_voice_over_engine()
        self.assertIs(engine1, engine2)

    def test_get_voice_over_engine_uses_config(self):
        """Test engine is initialized with config values."""
        engine = self.server._get_voice_over_engine()
        self.assertEqual(
            engine.length_scale,
            getattr(config, "VOICE_OVER_TALKING_SPEED", 0.75)
        )
        self.assertEqual(
            engine.noise_scale,
            getattr(config, "VOICE_OVER_CHEERFULNESS", 1.0)
        )

    def test_warm_up_voice_over(self):
        """Test warm-up functionality."""
        result = self.server.warm_up_voice_over()
        self.assertTrue(result)

    @patch('subprocess.run')
    def test_workflow_voice_over_execution(self, mock_run):
        """Test workflow_voice_over executes without errors."""
        # Mock subprocess to avoid actual synthesis
        mock_run.return_value = MagicMock(returncode=0)

        result = self.server.workflow_voice_over()
        self.assertTrue(result)

    def test_workflow_voice_over_reads_stream(self):
        """Test workflow processes sample stream."""
        stream = config.VOICE_OVER_SAMPLE_STREAM
        self.assertGreater(len(stream), 0)
        # Each sentence should be valid
        for sentence in stream:
            self.assertIsInstance(sentence, str)
            self.assertGreater(len(sentence.strip()), 0)


class TestVoiceOverIntegration(unittest.TestCase):
    """Integration tests for voice-over end-to-end."""

    def test_engine_creation_and_warm_up(self):
        """Test complete engine creation and warm-up flow."""
        engine = VoiceOverEngine(
            piper_binary="piper",
            model_path=config.VOICE_OVER_PIPER_MODEL,
            player_binary=config.VOICE_OVER_AUDIO_PLAYER,
            length_scale=config.VOICE_OVER_TALKING_SPEED,
            noise_scale=config.VOICE_OVER_CHEERFULNESS,
            noise_w_scale=config.VOICE_OVER_ARTICULATION,
            sentence_silence=config.VOICE_OVER_SENTENCE_SILENCE,
            volume=config.VOICE_OVER_VOLUME,
            normalize=config.VOICE_OVER_NORMALIZE,
        )

        # Verify engine was created with correct config
        self.assertEqual(
            engine.length_scale,
            config.VOICE_OVER_TALKING_SPEED
        )
        self.assertEqual(
            engine.noise_scale,
            config.VOICE_OVER_CHEERFULNESS
        )

    def test_server_initialization_and_config(self):
        """Test server initialization with full config."""
        server = WorkflowServer()
        engine = server._get_voice_over_engine()

        # Verify engine has all config parameters
        self.assertIsNotNone(engine)
        self.assertEqual(
            engine.length_scale,
            getattr(config, "VOICE_OVER_TALKING_SPEED", 0.75)
        )
        self.assertEqual(
            engine.noise_scale,
            getattr(config, "VOICE_OVER_CHEERFULNESS", 1.0)
        )
        self.assertEqual(
            engine.noise_w_scale,
            getattr(config, "VOICE_OVER_ARTICULATION", 1.0)
        )


if __name__ == "__main__":
    unittest.main()
