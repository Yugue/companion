#!/usr/bin/env python3
"""
CLI tool to analyze the latest WebP capture using Gemini API.
Streams responses by default for optimal TTFT (Time To First Token).
"""
import sys
import argparse
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from vision.gemini_client import analyze_latest_capture_inline_sync


def main():
    parser = argparse.ArgumentParser(
        description="Analyze the latest WebP screenshot with Gemini API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --prompt "What's on the screen?"
  %(prog)s --prompt "Describe this UI" --model gemini-2.5-flash
  %(prog)s --prompt "Find any errors" --nostream --dir custom_captures/
        """.strip()
    )

    parser.add_argument(
        "--prompt",
        type=str,
        required=True,
        help="Text prompt for image analysis"
    )

    parser.add_argument(
        "--dir",
        type=str,
        default="captures",
        help="Directory containing WebP captures (default: captures)"
    )

    parser.add_argument(
        "--model",
        type=str,
        default="gemini-2.5-flash-lite",
        choices=["gemini-2.5-flash-lite", "gemini-2.5-flash"],
        help="Gemini model to use (default: gemini-2.5-flash-lite)"
    )

    parser.add_argument(
        "--nostream",
        action="store_true",
        help="Disable streaming (wait for complete response)"
    )

    args = parser.parse_args()

    # Convert captures directory to full path
    captures_dir = Path(args.dir)
    if not captures_dir.exists():
        print(f"Error: Captures directory '{args.dir}' does not exist", file=sys.stderr)
        sys.exit(1)

    # Analyze the latest capture
    result = analyze_latest_capture_inline_sync(
        prompt=args.prompt,
        captures_dir=str(captures_dir),
        model=args.model,
        stream=not args.nostream
    )

    if result is None:
        sys.exit(1)

    # For non-streaming mode, print the result
    if args.nostream and result:
        print(result)


if __name__ == "__main__":
    main()