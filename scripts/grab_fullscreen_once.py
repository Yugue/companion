#!/usr/bin/env python3
"""
CLI demo for one-shot screenshot capture using ScreenCaptureKit.
"""
import sys
import os
import argparse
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
        help="Save as PNG (default)"
    )
    parser.add_argument(
        "--raw", 
        action="store_true", 
        help="Return raw pixel buffer info instead of PNG"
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
    
    args = parser.parse_args()
    
    # Determine output format
    return_png = not args.raw
    
    try:
        print(f"Capturing screenshot...")
        
        # Determine save behavior
        save_to_file = args.output is None  # Save with timestamp if no specific output
        capture_dir = Path(args.save_dir) if args.save_dir else None
        
        if save_to_file:
            # Use timestamped file saving
            result = capture_fullscreen_once(
                width=args.width,
                height=args.height,
                save_to_file=True,
                capture_dir=capture_dir,
                timeout_sec=args.timeout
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
                timeout_sec=args.timeout
            )
            
            if result is None:
                print("Error: No screenshot captured")
                return 1
            
            if return_png:
                # Save PNG to specified file
                with open(args.output, "wb") as f:
                    f.write(result)
                print(f"Screenshot saved to {args.output}")
                print(f"Size: {len(result)} bytes")
            else:
                # Display raw buffer info
                print(f"Raw pixel buffer captured:")
                print(f"  Buffer size: {len(result)} bytes")
                if args.width and args.height:
                    bytes_per_pixel = 4  # BGRA
                    calculated_size = args.width * args.height * bytes_per_pixel
                    print(f"  Dimensions: {args.width}x{args.height}")
                    print(f"  Expected size: {calculated_size} bytes")
                    if len(result) > calculated_size:
                        bytes_per_row = len(result) // args.height
                        print(f"  Bytes per row: {bytes_per_row} (includes padding)")
        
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

