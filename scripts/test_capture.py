#!/usr/bin/env python3
"""
Quick test script to verify capture is working
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from capture.mac_screencap_once import capture_fullscreen_once

try:
    print("Testing capture...")
    result = capture_fullscreen_once(width=800, height=600, timeout_sec=2.0)
    if result:
        print(f"✓ Capture successful! Size: {len(result)} bytes")
    else:
        print("✗ No data captured")
except PermissionError as e:
    print(f"✗ Permission Error: {e}")
    print("\nPlease grant Screen Recording permission in System Settings")
except Exception as e:
    print(f"✗ Error: {e}")
