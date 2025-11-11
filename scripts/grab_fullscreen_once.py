#!/usr/bin/env python3
"""
CLI demo for one-shot screenshot capture using ScreenCaptureKit.
"""
import sys
import os
import argparse
import time
from pathlib import Path

# Add parent directory to path to import capture module
sys.path.insert(0, str(Path(__file__).parent.parent))

from capture.mac_screencap_once import capture_fullscreen_once


def main():
    parser = argparse.ArgumentParser(
        description="Capture a single screenshot of the entire screen on macOS"
    )
    parser.add_argument(
        "--width", 
        type=int, 
        help="Target width for GPU downscale (default: native resolution)"
    )
    parser.add_argument(
        "--height", 
        type=int, 
        help="Target height for GPU downscale (default: native resolution)"
    )
    parser.add_argument(
        "--png", 
        action="store_true", 
        default=True, 
        help="Save as WebP (default)"
    )
    parser.add_argument(
        "--raw", 
        action="store_true", 
        help="Return raw pixel buffer info instead of WebP"
    )
    parser.add_argument(
        "--timeout", 
        type=float, 
        default=3.0, 
        help="Capture timeout in seconds (default: 3.0)"
    )
    parser.add_argument(
        "--output", 
        type=str, 
        help="Output filename (default: timestamped file in capture/captured/)"
    )
    parser.add_argument(
        "--save-dir",
        type=str,
        help="Directory to save captures (default: capture/captured/)"
    )
    parser.add_argument(
        "--show-timing",
        action="store_true",
        help="Show capture timing information"
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable content caching for this capture"
    )
    
    args = parser.parse_args()
    
    # Determine output format
    return_png = not args.raw
    
    try:
        # Warm up for best performance
        if args.show_timing:
            warmup_start = time.perf_counter()
            try:
                # Do a quick warm-up capture
                capture_fullscreen_once(width=320, height=240, timeout_sec=1.0, use_cache=False)
            except:
                pass
            warmup_time = time.perf_counter() - warmup_start
            print(f"Warm-up time: {warmup_time*1000:.2f} ms")
        
        print(f"Capturing screenshot...")
        
        # Measure total time
        capture_start = time.perf_counter()
        
        # Determine save behavior
        save_to_file = args.output is None  # Save with timestamp if no specific output
        capture_dir = Path(args.save_dir) if args.save_dir else None
        use_cache = not args.no_cache
        
        # Use optimized implementation (only one now)
        if save_to_file:
            # Use timestamped file saving
            result = capture_fullscreen_once(
                width=args.width,
                height=args.height,
                save_to_file=True,
                capture_dir=capture_dir,
                timeout_sec=args.timeout,
                use_cache=use_cache
            )
            if result:
                print(f"Screenshot saved to {result}")
                print(f"Size: {result.stat().st_size} bytes")
        else:
            # Capture to memory
            result = capture_fullscreen_once(
                width=args.width,
                height=args.height,
                return_png=return_png,
                timeout_sec=args.timeout,
                use_cache=use_cache
            )
            
            if result is None:
                print("Error: No screenshot captured")
                return 1
            
            if return_png:
                # Save WebP to specified file
                with open(args.output, "wb") as f:
                    f.write(result)
                print(f"Screenshot saved to {args.output}")
                print(f"Size: {len(result)} bytes")
            else:
                # Raw buffer not supported anymore
                print("Error: Raw pixel buffer output is not supported")
        
        # Show total capture time
        total_time = time.perf_counter() - capture_start
        print(f"\nTotal capture time: {total_time*1000:.2f} ms")
        
        # Explain timing if this seems slow
        if total_time > 0.150:  # More than 150ms
            print("\nNote: This includes Python startup and import time.")
            print("The capture system uses a 5-second cache that only works within")
            print("the same process. For faster captures, use:")
            print("  - The Python API directly in your application")
            print("  - Multiple captures in the same script")
            print("  - Run with --show-timing to see breakdown")
        
        return 0
        
    except PermissionError as e:
        print(f"\nPermission Error: {e}")
        print("\nTo grant Screen Recording permission:")
        print("1. Open System Settings")
        print("2. Go to Privacy & Security → Screen Recording")
        print("3. Enable permission for Terminal (or your IDE)")
        print("4. Restart this application and try again")
        return 1
        
    except Exception as e:
        print(f"\nError: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

