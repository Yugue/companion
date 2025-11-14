#!/usr/bin/env python3
"""
Essential unit tests for Gemini module.
Tests core production behaviors with minimal, clean code.
"""
import unittest
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from vision import gemini


class TestGeminiCore(unittest.TestCase):
    """Test core Gemini functionality."""

    def setUp(self):
        """Reset cache before each test."""
        gemini._cache = {
            'api_key': None,
            'models': {},
            'configured': False,
            'prewarm_done': False,
        }

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key_123"})
    def test_api_key_valid(self):
        """Test API key retrieval with valid key."""
        key = gemini.get_api_key()
        self.assertEqual(key, "test_key_123")
        # Test caching
        key2 = gemini.get_api_key()
        self.assertEqual(key2, "test_key_123")
        self.assertIs(key, key2)  # Same cached object

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_api_key_missing(self):
        """Test API key retrieval fails appropriately."""
        with self.assertRaises(SystemExit) as cm:
            gemini.get_api_key()
        self.assertEqual(cm.exception.code, 1)

    @patch('google.generativeai.configure')
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"})
    def test_model_caching(self, mock_configure):
        """Test model instances are cached and reused."""
        # First call creates model
        model1 = gemini.get_or_create_model("gemini-2.5-flash-lite")
        self.assertIsNotNone(model1)
        mock_configure.assert_called_once()

        # Second call reuses cached model
        model2 = gemini.get_or_create_model("gemini-2.5-flash-lite")
        self.assertIs(model1, model2)  # Same instance
        mock_configure.assert_called_once()  # Not called again

    @patch('google.generativeai.configure')
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"})
    def test_prewarm(self, mock_configure):
        """Test pre-warming initializes model without errors."""
        result = gemini.prewarm()
        self.assertTrue(result)
        self.assertTrue(gemini._cache['prewarm_done'])

        # Second call should be instant (already warmed)
        start = time.perf_counter()
        result2 = gemini.prewarm()
        elapsed = time.perf_counter() - start
        self.assertTrue(result2)
        self.assertLess(elapsed, 0.001)  # Should be instant


class TestGeminiAnalysis(unittest.TestCase):
    """Test WebP analysis functionality."""

    def setUp(self):
        """Setup mocked model."""
        self.mock_model = MagicMock()
        gemini._cache['models']['gemini-2.5-flash-lite'] = self.mock_model
        gemini._cache['configured'] = True

    def test_analyze_webp_bytes_streaming(self):
        """Test streaming analysis of WebP bytes."""
        # Setup mock response
        mock_chunk = MagicMock()
        mock_chunk.text = "Test response"
        self.mock_model.generate_content.return_value = [mock_chunk]

        # Test with small WebP data
        webp_data = b"fake_webp_data"
        result = gemini.analyze_webp_bytes(
            webp_data=webp_data,
            prompt="test prompt",
            stream=True
        )

        self.assertEqual(result, "Test response")
        self.mock_model.generate_content.assert_called_once()

    def test_analyze_webp_bytes_size_limit(self):
        """Test rejection of oversized images."""
        # Create data over 20MB limit
        large_data = b"x" * (21 * 1024 * 1024)

        result = gemini.analyze_webp_bytes(
            webp_data=large_data,
            prompt="test",
            stream=False
        )

        self.assertIsNone(result)
        self.mock_model.generate_content.assert_not_called()

    def test_analyze_webp_bytes_invalid_model(self):
        """Test handling of invalid model names."""
        result = gemini.analyze_webp_bytes(
            webp_data=b"data",
            prompt="test",
            model="invalid-model"
        )

        self.assertIsNone(result)
        self.mock_model.generate_content.assert_not_called()


class TestGeminiProduction(unittest.TestCase):
    """Test production-critical behaviors."""

    @patch('google.generativeai.GenerativeModel')
    @patch('google.generativeai.configure')
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"})
    def test_connection_persistence(self, mock_configure, mock_model_class):
        """Test connection/model persists across multiple calls."""
        # Reset cache for this test
        gemini._cache = {
            'api_key': None,
            'models': {},
            'configured': False,
            'prewarm_done': False,
        }

        # Setup
        mock_model = MagicMock()
        mock_model_class.return_value = mock_model

        # First call creates model
        model1 = gemini.get_or_create_model()

        # Multiple subsequent calls should reuse same model
        for _ in range(3):
            model = gemini.get_or_create_model()
            self.assertIs(model, model1)

        # Model should only be created once
        mock_model_class.assert_called_once()
        mock_configure.assert_called_once()

    @patch('google.generativeai.configure')
    @patch('google.generativeai.GenerativeModel')
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"})
    def test_error_handling_silent_fail(self, mock_model_class, mock_configure):
        """Test graceful error handling in production."""
        # Reset cache
        gemini._cache = {
            'api_key': None,
            'models': {},
            'configured': False,
            'prewarm_done': False,
        }

        # Setup model to raise exception
        mock_model = MagicMock()
        mock_model.generate_content.side_effect = Exception("API Error")
        mock_model_class.return_value = mock_model

        # Should return None on error, not crash
        result = gemini.analyze_webp_bytes(
            webp_data=b"test_data",
            prompt="test",
            stream=False
        )

        self.assertIsNone(result)  # Silent fail

    @patch('google.generativeai.configure')
    def test_generation_config_optimized(self, mock_configure):
        """Test generation config is optimized for speed."""
        with patch('google.generativeai.GenerativeModel') as mock_model:
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"}):
                # Reset cache
                gemini._cache = {
                    'api_key': None,
                    'models': {},
                    'configured': False,
                    'prewarm_done': False,
                }

                gemini.get_or_create_model()

                # Verify optimized config
                mock_model.assert_called_once()
                call_args = mock_model.call_args

                if call_args and call_args[1]:
                    config = call_args[1].get('generation_config', {})

                    self.assertEqual(config['temperature'], 0.1)  # Low for speed
                    self.assertEqual(config['top_k'], 10)  # Minimal choices
                    self.assertEqual(config['candidate_count'], 1)  # No alternatives
                    self.assertLessEqual(config['max_output_tokens'], 400)  # Limited


class TestGeminiIntegration(unittest.TestCase):
    """Test integration with file system."""

    def test_find_latest_webp(self):
        """Test finding latest WebP file."""
        import tempfile
        import time

        with tempfile.TemporaryDirectory() as tmpdir:
            # No files
            result = gemini.find_latest_webp(tmpdir)
            self.assertIsNone(result)

            # Create test files
            old_file = Path(tmpdir) / "old.webp"
            old_file.touch()

            time.sleep(0.01)

            new_file = Path(tmpdir) / "new.webp"
            new_file.touch()

            # Should find newest
            result = gemini.find_latest_webp(tmpdir)
            self.assertEqual(result.name, "new.webp")


def run_essential_tests():
    """Run only the essential tests with clean output."""
    # Create test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Add essential test classes
    suite.addTests(loader.loadTestsFromTestCase(TestGeminiCore))
    suite.addTests(loader.loadTestsFromTestCase(TestGeminiAnalysis))
    suite.addTests(loader.loadTestsFromTestCase(TestGeminiProduction))
    suite.addTests(loader.loadTestsFromTestCase(TestGeminiIntegration))

    # Run with minimal verbosity
    runner = unittest.TextTestRunner(verbosity=1)
    result = runner.run(suite)

    # Summary
    print("\n" + "=" * 50)
    print("GEMINI TEST SUMMARY")
    print("=" * 50)
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")

    if result.wasSuccessful():
        print("\n✅ All essential tests passed!")
        print("\nTested behaviors:")
        print("  • API key management & caching")
        print("  • Model instance persistence")
        print("  • Pre-warming functionality")
        print("  • WebP analysis with size limits")
        print("  • Error handling & silent fails")
        print("  • Optimized generation config")
        print("  • File system integration")
        return 0
    else:
        print("\n❌ Some tests failed")
        return 1


if __name__ == "__main__":
    sys.exit(run_essential_tests())