#!/usr/bin/env python3
"""
Simple capture server that keeps the cache warm for fast captures
"""
import sys
import time
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from capture.mac_screencap_once import capture_fullscreen_once

def warm_up():
    """Warm up the capture system"""
    print("Warming up capture system...")
    try:
        capture_fullscreen_once(width=320, height=240, timeout_sec=2.0)
        print("Warm-up complete!")
        return True
    except Exception as e:
        print(f"Warm-up failed: {e}")
        return False

def run_server():
    """Simple interactive capture server"""
    print("Capture Server Started")
    print("=" * 60)
    print("Commands:")
    print("  c - Capture screenshot (1920x1080)")
    print("  f - Capture fullscreen (native resolution)")
    print("  s - Show statistics")
    print("  q - Quit")
    print("=" * 60)
    
    if not warm_up():
        return
    
    capture_count = 0
    total_time = 0
    min_time = float('inf')
    max_time = 0
    
    while True:
        try:
            cmd = input("\n> ").strip().lower()
            
            if cmd == 'q':
                break
            elif cmd == 'c':
                start = time.perf_counter()
                result = capture_fullscreen_once(
                    width=1920,
                    height=1080,
                    save_to_file=True,
                    use_cache=True
                )
                elapsed = time.perf_counter() - start
                
                capture_count += 1
                total_time += elapsed
                min_time = min(min_time, elapsed)
                max_time = max(max_time, elapsed)
                
                print(f"Captured in {elapsed*1000:.2f} ms")
                print(f"Saved to: {result}")
                
            elif cmd == 'f':
                start = time.perf_counter()
                result = capture_fullscreen_once(
                    save_to_file=True,
                    use_cache=True
                )
                elapsed = time.perf_counter() - start
                
                capture_count += 1
                total_time += elapsed
                min_time = min(min_time, elapsed)
                max_time = max(max_time, elapsed)
                
                print(f"Captured in {elapsed*1000:.2f} ms")
                print(f"Saved to: {result}")
                
            elif cmd == 's':
                if capture_count > 0:
                    avg_time = total_time / capture_count
                    print(f"\nStatistics:")
                    print(f"  Captures:    {capture_count}")
                    print(f"  Average:     {avg_time*1000:.2f} ms")
                    print(f"  Minimum:     {min_time*1000:.2f} ms")
                    print(f"  Maximum:     {max_time*1000:.2f} ms")
                else:
                    print("No captures yet!")
            else:
                print("Unknown command. Use c, f, s, or q.")
                
        except KeyboardInterrupt:
            print("\nExiting...")
            break
        except Exception as e:
            print(f"Error: {e}")
    
    print("\nCapture server stopped.")

if __name__ == "__main__":
    run_server()
