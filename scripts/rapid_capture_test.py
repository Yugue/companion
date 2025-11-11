#!/usr/bin/env python3
"""
Test rapid captures to demonstrate caching benefits
"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from capture.mac_screencap_once import capture_fullscreen_once

def test_rapid_captures():
    """Test multiple rapid captures"""
    print("Rapid Capture Performance Test")
    print("=" * 50)
    
    # Test without cache
    print("\nWithout Content Caching - 5 rapid captures:")
    no_cache_times = []
    
    for i in range(5):
        start = time.perf_counter()
        capture_fullscreen_once(width=800, height=600, timeout_sec=2.0, use_cache=False)
        elapsed = time.perf_counter() - start
        no_cache_times.append(elapsed)
        print(f"  Capture {i+1}: {elapsed*1000:6.2f} ms")
    
    print(f"  Average: {sum(no_cache_times)/len(no_cache_times)*1000:6.2f} ms")
    
    # Test with cache
    print("\nWith Content Caching - 5 rapid captures:")
    cache_times = []
    
    for i in range(5):
        start = time.perf_counter()
        capture_fullscreen_once(width=800, height=600, timeout_sec=2.0, use_cache=True)
        elapsed = time.perf_counter() - start
        cache_times.append(elapsed)
        print(f"  Capture {i+1}: {elapsed*1000:6.2f} ms")
    
    print(f"  Average: {sum(cache_times)/len(cache_times)*1000:6.2f} ms")
    
    # Compare
    no_cache_avg = sum(no_cache_times) / len(no_cache_times) * 1000
    cache_avg = sum(cache_times) / len(cache_times) * 1000
    improvement = (no_cache_avg - cache_avg) / no_cache_avg * 100
    
    print(f"\nImprovement with caching: {improvement:.1f}% faster ({no_cache_avg:.1f}ms → {cache_avg:.1f}ms)")
    print("\nNote: Content caching stores display information for 5 seconds")

if __name__ == "__main__":
    test_rapid_captures()
