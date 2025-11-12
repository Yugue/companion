#!/usr/bin/env python3
"""
Essential unit tests for Gemini Vision integration.
Focused on core functionality without external dependencies.
"""
import unittest
import tempfile
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from vision.gemini_client import (
    find_latest_webp,
    validate_webp_file,
    get_api_key
)


class TestGeminiVision(unittest.TestCase):
    """Essential tests for Gemini Vision functionality."""

    def setUp(self):
        """Create temporary test directory."""
        self.test_dir = tempfile.mkdtemp()
        self.test_path = Path(self.test_dir)

    def tearDown(self):
        """Clean up test files."""
        import shutil
        shutil.rmtree(self.test_dir)

    def test_find_latest_webp_empty_dir(self):
        """Test finding WebP in empty directory."""
        result = find_latest_webp(self.test_dir)
        self.assertIsNone(result)

    def test_find_latest_webp_no_webp_files(self):
        """Test directory with non-WebP files."""
        # Create non-WebP files
        (self.test_path / "image.png").touch()
        (self.test_path / "document.txt").touch()

        result = find_latest_webp(self.test_dir)
        self.assertIsNone(result)

    def test_find_latest_webp_single_file(self):
        """Test finding single WebP file."""
        webp_file = self.test_path / "capture.webp"
        webp_file.touch()

        result = find_latest_webp(self.test_dir)
        self.assertEqual(result, webp_file)

    def test_find_latest_webp_multiple_files(self):
        """Test finding newest among multiple WebP files."""
        import time

        # Create files with different timestamps
        old_file = self.test_path / "old.webp"
        old_file.touch()

        time.sleep(0.01)  # Ensure different mtime

        new_file = self.test_path / "new.webp"
        new_file.touch()

        result = find_latest_webp(self.test_dir)
        self.assertEqual(result.name, "new.webp")

    def test_validate_webp_wrong_extension(self):
        """Test validation rejects non-WebP extensions."""
        png_file = self.test_path / "image.png"
        png_file.touch()

        is_valid, error_msg = validate_webp_file(png_file)
        self.assertFalse(is_valid)
        self.assertIn(".png", error_msg)

    def test_validate_webp_correct_extension(self):
        """Test validation accepts WebP extension."""
        webp_file = self.test_path / "image.webp"
        webp_file.write_bytes(b"fake webp content")

        is_valid, error_msg = validate_webp_file(webp_file)
        self.assertTrue(is_valid)
        self.assertEqual(error_msg, "")

    def test_validate_webp_file_too_large(self):
        """Test validation rejects files over 20MB."""
        webp_file = self.test_path / "large.webp"
        # Create a file just over 20MB
        webp_file.write_bytes(b"x" * (20 * 1024 * 1024 + 1))

        is_valid, error_msg = validate_webp_file(webp_file)
        self.assertFalse(is_valid)
        self.assertIn("20 MB", error_msg)
        self.assertIn("Downscale", error_msg)

    def test_validate_webp_file_under_limit(self):
        """Test validation accepts files under 20MB."""
        webp_file = self.test_path / "normal.webp"
        # Create a 1MB file
        webp_file.write_bytes(b"x" * (1024 * 1024))

        is_valid, error_msg = validate_webp_file(webp_file)
        self.assertTrue(is_valid)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key_123"})
    def test_get_api_key_valid(self):
        """Test API key retrieval with valid key."""
        key = get_api_key()
        self.assertEqual(key, "test_key_123")

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_get_api_key_empty(self):
        """Test API key retrieval with empty key."""
        with self.assertRaises(SystemExit) as cm:
            get_api_key()
        self.assertEqual(cm.exception.code, 1)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "your_gemini_api_key_here"})
    def test_get_api_key_placeholder(self):
        """Test API key retrieval with placeholder."""
        with self.assertRaises(SystemExit) as cm:
            get_api_key()
        self.assertEqual(cm.exception.code, 1)

    @patch.dict(os.environ, {}, clear=True)
    def test_get_api_key_missing(self):
        """Test API key retrieval when not set."""
        # Ensure GEMINI_API_KEY is not in environment
        os.environ.pop("GEMINI_API_KEY", None)
        with self.assertRaises(SystemExit) as cm:
            get_api_key()
        self.assertEqual(cm.exception.code, 1)


class TestGeminiIntegration(unittest.TestCase):
    """Integration tests for the complete pipeline."""

    @patch('google.generativeai.GenerativeModel')
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"})
    def test_analyze_with_mock_api(self, mock_model_class):
        """Test analysis flow with mocked API."""
        from vision.gemini_client import analyze_latest_capture_inline_sync

        # Setup mock
        mock_model = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "This is a test response"
        mock_model.generate_content.return_value = mock_response
        mock_model_class.return_value = mock_model

        with tempfile.TemporaryDirectory() as tmpdir:
            # Create test WebP file
            test_file = Path(tmpdir) / "test.webp"
            test_file.write_bytes(b"fake webp content")

            # Test non-streaming mode
            result = analyze_latest_capture_inline_sync(
                prompt="Test prompt",
                captures_dir=tmpdir,
                model="gemini-2.5-flash-lite",
                stream=False
            )

            self.assertEqual(result, "This is a test response")
            mock_model.generate_content.assert_called_once()

    def test_analyze_no_webp_files(self):
        """Test handling when no WebP files exist."""
        from vision.gemini_client import analyze_latest_capture_inline_sync

        with tempfile.TemporaryDirectory() as tmpdir:
            result = analyze_latest_capture_inline_sync(
                prompt="Test",
                captures_dir=tmpdir,
                stream=False
            )

            self.assertIsNone(result)

    def test_analyze_invalid_model(self):
        """Test handling of invalid model selection."""
        from vision.gemini_client import analyze_latest_capture_inline_sync

        with tempfile.TemporaryDirectory() as tmpdir:
            result = analyze_latest_capture_inline_sync(
                prompt="Test",
                captures_dir=tmpdir,
                model="invalid-model",
                stream=False
            )

            self.assertIsNone(result)


if __name__ == "__main__":
    # Run tests with minimal verbosity
    unittest.main(verbosity=1)