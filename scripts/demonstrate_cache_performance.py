#!/usr/bin/env python3
"""
Demonstrate the difference between cold start and cached performance
"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from capture.mac_screencap_once import capture_fullscreen_once

def main():
    print("Performance Demonstration: Cold Start vs Cached")
    print("=" * 60)
    
    # First capture - cold start (includes import time, content discovery, etc)
    print("\n1. COLD START (First Capture):")
    start = time.perf_counter()
    result = capture_fullscreen_once(
        width=1920, 
        height=1080, 
        save_to_file=True,
        use_cache=True
    )
    cold_time = time.perf_counter() - start
    print(f"   Time: {cold_time*1000:.2f} ms")
    print(f"   File: {result}")
    
    # Short delay
    time.sleep(0.1)
    
    # Second capture - benefits from caching
    print("\n2. CACHED (Second Capture - Same Process):")
    start = time.perf_counter()
    result = capture_fullscreen_once(
        width=1920, 
        height=1080, 
        save_to_file=True,
        use_cache=True
    )
    cached_time = time.perf_counter() - start
    print(f"   Time: {cached_time*1000:.2f} ms")
    print(f"   File: {result}")
    
    # Third capture - still cached
    print("\n3. CACHED (Third Capture - Same Process):")
    start = time.perf_counter()
    result = capture_fullscreen_once(
        width=1920, 
        height=1080, 
        save_to_file=True,
        use_cache=True
    )
    cached_time2 = time.perf_counter() - start
    print(f"   Time: {cached_time2*1000:.2f} ms")
    print(f"   File: {result}")
    
    # Summary
    print(f"\nSUMMARY:")
    print(f"  Cold Start:      {cold_time*1000:.2f} ms")
    print(f"  Cached Average:  {(cached_time + cached_time2)/2*1000:.2f} ms")
    print(f"  Improvement:     {(1 - (cached_time + cached_time2)/2/cold_time)*100:.1f}%")
    
    print("\nNOTE: Each new process invocation starts with a cold cache!")
    print("The caching only helps within the same Python process.")

if __name__ == "__main__":
    main()
