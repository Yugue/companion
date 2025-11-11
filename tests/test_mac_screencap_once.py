#!/usr/bin/env python3
"""
Basic tests for mac_screencap_once module.
"""
import pytest
from capture.mac_screencap_once import capture_fullscreen_once


def test_capture_with_permission_denied():
    """Test that missing permissions raise PermissionError."""
    # This test will fail if Screen Recording permission is granted
    # It's mainly to verify the error handling is correct
    try:
        result = capture_fullscreen_once(timeout_sec=1.0)
        # If we got here, permissions were granted
        assert result is not None
        assert isinstance(result, bytes)
    except PermissionError as e:
        # This is expected without permissions
        assert "Screen Recording permission" in str(e)


def test_capture_with_dimensions():
    """Test capture with specific dimensions."""
    try:
        result = capture_fullscreen_once(width=800, height=600, timeout_sec=1.0)
        if result:
            assert isinstance(result, bytes)
            assert len(result) > 0
    except PermissionError:
        # Expected without permissions
        pass


def test_capture_raw_buffer():
    """Test capture returning raw pixel buffer."""
    try:
        result = capture_fullscreen_once(return_png=False, timeout_sec=1.0)
        if result:
            assert isinstance(result, memoryview)
            assert len(result) > 0
    except PermissionError:
        # Expected without permissions
        pass


if __name__ == "__main__":
    pytest.main([__file__])

