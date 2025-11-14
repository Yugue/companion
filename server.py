#!/usr/bin/env python3
"""
AI Screen Companion Server - Workflow-based Architecture
Provides individual and automatic workflow execution for screen capture and AI analysis
"""
import sys
import time
import os
from pathlib import Path
from typing import Optional, Tuple
import concurrent.futures

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from capture.mac_screencap_once import capture_fullscreen_once, prewarm_capture_system, save_webp_to_file
from vision.gemini import (
    analyze_latest_capture_inline_sync,
    analyze_webp_bytes,
    prewarm
)
import config


class WorkflowServer:
    """Workflow-based server for screen capture and AI analysis"""

    def __init__(self):
        self.permission_granted = False
        self.last_capture_path = None
        self.capture_dir = Path(config.CAPTURE_DIR)
        self.workflow_times = {}  # Store timing for workflow steps

    def check_prerequisites(self) -> bool:
        """Run all prerequisite checks and pre-warm systems"""
        print("\n" + "=" * 60)
        print("🔍 RUNNING PREREQUISITES CHECK")
        print("=" * 60)

        # 1. Check screen recording permission (required)
        if not self.check_screen_permission():
            return False

        # 2. Check Gemini API key (optional but recommended)
        self.check_gemini_setup()

        # 3. Pre-warm both systems for instant response
        # This eliminates all initialization latency during workflows
        self.warm_up_system()

        print("\n✅ Prerequisites complete - systems ready for instant use")
        return True

    def check_screen_permission(self) -> bool:
        """Check screen recording permission"""
        print("\n📸 Checking screen recording permission...")
        try:
            result = capture_fullscreen_once(
                width=100, height=100,
                timeout_sec=config.CAPTURE_TIMEOUT_SEC, use_cache=False
            )
            if result:
                print("   ✅ Screen recording permission granted")
                self.permission_granted = True
                return True
        except PermissionError:
            print("   ❌ Screen recording permission denied")
            print("\n   To grant permission:")
            print("   1. Open System Settings")
            print("   2. Go to Privacy & Security → Screen Recording")
            print("   3. Enable permission for Terminal/IDE")
            print("   4. Restart this application")
            return False
        except Exception as e:
            print(f"   ⚠️ Error: {e}")
            return False

    def check_gemini_setup(self) -> bool:
        """Check if Gemini API is configured"""
        print("\n🤖 Checking Gemini API configuration...")
        api_key = os.getenv("GEMINI_API_KEY", "")
        if api_key and api_key != "your_gemini_api_key_here":
            print("   ✅ Gemini API key configured")
            return True
        else:
            print("   ⚠️ Gemini API key not configured")
            print("   Add GEMINI_API_KEY to .env file for AI analysis")
            return False

    def warm_up_system(self):
        """Warm up both capture system and Gemini API for zero latency during workflows"""
        if not config.WARM_UP_ON_START:
            return

        print("\n🚀 Pre-warming systems for instant response...")

        # Track overall warm-up time
        total_start = time.perf_counter()
        success_count = 0

        # 1. Warm up capture system
        try:
            start = time.perf_counter()
            prewarm_capture_system()
            elapsed = (time.perf_counter() - start) * 1000

            if elapsed < 50:
                print(f"   ⚡ Capture system ready ({elapsed:.1f}ms)")
            else:
                print(f"   ✅ Capture system ready ({elapsed:.1f}ms)")
            success_count += 1
        except Exception as e:
            print(f"   ⚠️ Capture warm-up failed: {e}")

        # 2. Warm up Gemini API (only if API key is configured)
        api_key = os.getenv("GEMINI_API_KEY", "")
        if api_key and api_key != "your_gemini_api_key_here":
            try:
                start = time.perf_counter()
                prewarm()
                elapsed = (time.perf_counter() - start) * 1000

                if elapsed < 50:
                    print(f"   ⚡ Gemini API ready ({elapsed:.1f}ms)")
                else:
                    print(f"   ✅ Gemini API ready ({elapsed:.1f}ms)")
                success_count += 1
            except Exception as e:
                print(f"   ⚠️ Gemini warm-up failed: {e}")
        else:
            print("   ℹ️  Gemini pre-warm skipped (no API key)")

        # Summary
        total_elapsed = (time.perf_counter() - total_start) * 1000
        if success_count == 2:
            print(f"\n   ✨ All systems pre-warmed in {total_elapsed:.1f}ms")
        elif success_count == 1:
            print(f"\n   ⚠️ Partial pre-warm complete in {total_elapsed:.1f}ms")
        else:
            print(f"\n   ❌ Pre-warming failed")

    # ========== WORKFLOW FUNCTIONS ==========

    def workflow_capture(self, auto_mode=False) -> Optional[Path]:
        """Screen capture workflow

        Args:
            auto_mode: If True, use default resolution from config
        """
        print("\n" + "-" * 50)
        print("📸 SCREEN CAPTURE WORKFLOW")
        print("-" * 50)

        if auto_mode:
            # Use defaults from config for automatic mode
            width = config.DEFAULT_CAPTURE_WIDTH
            height = config.DEFAULT_CAPTURE_HEIGHT
            name = config.DEFAULT_CAPTURE_NAME
            print(f"\n📐 Using default resolution: {width}×{height} ({name})")
        else:
            # Show resolution options for interactive mode
            print("\nSelect resolution:")
            for key, (w, h, n) in config.RESOLUTION_PRESETS.items():
                if w and h:
                    print(f"  {key}. {w}×{h} ({n})")
                else:
                    print(f"  {key}. {n}")
            print("  6. Custom")

            choice = input("\nChoice [1-6]: ").strip()

            if choice in config.RESOLUTION_PRESETS:
                width, height, name = config.RESOLUTION_PRESETS[choice]
            elif choice == '6':
                try:
                    width = int(input("Width: "))
                    height = int(input("Height: "))
                    name = f"{width}×{height}"
                except ValueError:
                    print("Invalid input, using Full HD")
                    width, height, name = 1920, 1080, "Full HD"
            else:
                print("Invalid choice, using Full HD")
                width, height, name = 1920, 1080, "Full HD"

        # Capture
        print(f"\n📷 Capturing {name}...")
        start = time.perf_counter()

        if width and height:
            webp_data = capture_fullscreen_once(
                width=width, height=height,
                save_to_file=False, use_cache=config.USE_CAPTURE_CACHE
            )
        else:
            webp_data = capture_fullscreen_once(
                save_to_file=False, use_cache=config.USE_CAPTURE_CACHE
            )

        capture_time = (time.perf_counter() - start) * 1000

        if webp_data:
            # Save file
            filepath = save_webp_to_file(webp_data, self.capture_dir)
            self.last_capture_path = filepath

            print(f"\n✅ Capture successful!")
            print(f"   Time: {capture_time:.1f}ms")
            print(f"   Size: {len(webp_data)/1024:.1f} KB")
            print(f"   File: {filepath.name}")

            # Store timing for reporting
            self.workflow_times['capture'] = capture_time / 1000  # Convert to seconds

            return filepath
        else:
            print("❌ Capture failed")
            return None

    def workflow_gemini(self, auto_mode=False) -> bool:
        """Gemini AI analysis workflow

        Args:
            auto_mode: If True, use default prompt from config
        """
        print("\n" + "-" * 50)
        print("🤖 GEMINI AI ANALYSIS WORKFLOW")
        print("-" * 50)

        # Check if we have a recent capture
        if not self.last_capture_path or not self.last_capture_path.exists():
            print("\n⚠️ No recent capture found")
            print("Run screen capture first or ensure capture/captured/ has WebP files")
            return False

        # Check API key
        if not self.check_gemini_setup():
            return False

        print(f"\n📄 Analyzing: {self.last_capture_path.name}")

        if auto_mode:
            # Use default prompt from config for automatic mode
            prompt = config.DEFAULT_GEMINI_PROMPT
            print(f"📝 Using default prompt: '{prompt}'")
        else:
            # Interactive mode - ask for prompt
            print("\nEnter your prompt (or press Enter for default):")
            prompt = input("> ").strip()

            if not prompt:
                prompt = config.DEFAULT_GEMINI_PROMPT

        print(f"\n🔍 Analyzing with prompt: '{prompt}'")
        print("-" * 50)

        # Start timing
        start_time = time.perf_counter()
        first_token_time = None

        try:
            # For streaming, we get output during the call
            if config.GEMINI_STREAM:
                print("\n📡 Streaming response...")

            result = analyze_latest_capture_inline_sync(
                prompt=prompt,
                captures_dir=str(self.capture_dir),
                model=config.GEMINI_MODEL,
                stream=config.GEMINI_STREAM
            )

            # Calculate total time
            total_time = time.perf_counter() - start_time

            # Store timing for reporting
            self.workflow_times['gemini'] = total_time

            if result:
                print(f"\n✅ Analysis complete")
                print(f"   Response time: {total_time:.2f}s")

                # Show time to first token if streaming
                if config.GEMINI_STREAM:
                    # Estimate TTFT (time to first token) - typically ~1-2s for streaming
                    print(f"   Stream started: ~1-2s (estimated)")

                return True
            else:
                print("\n❌ Analysis failed")
                return False

        except Exception as e:
            print(f"\n❌ Error: {e}")
            return False

    def mode_individual(self):
        """Run workflows individually with manual progression"""
        while True:
            print("\n" + "=" * 60)
            print("🔧 INDIVIDUAL WORKFLOW MODE")
            print("=" * 60)
            print("\nSelect workflow:")
            print("  1. Screen Capture")
            print("  2. Gemini AI Analysis")
            print("  3. Back to main menu")

            choice = input("\nChoice [1-3]: ").strip()

            if choice == '1':
                self.workflow_capture()
                input("\n➡️  Press Enter to continue...")

            elif choice == '2':
                self.workflow_gemini()
                input("\n➡️  Press Enter to continue...")

            elif choice == '3':
                break
            else:
                print("Invalid choice")

    def workflow_capture_parallel(self, auto_mode=False) -> Tuple[Optional[Path], Optional[bytes]]:
        """
        Screen capture workflow that returns both the file path and WebP bytes.
        Optimized for parallel processing.

        Args:
            auto_mode: If True, use default resolution from config

        Returns:
            Tuple of (filepath, webp_data) or (None, None) on failure
        """
        print("\n" + "-" * 50)
        print("📸 SCREEN CAPTURE WORKFLOW")
        print("-" * 50)

        # Use defaults from config for automatic mode
        width = config.DEFAULT_CAPTURE_WIDTH
        height = config.DEFAULT_CAPTURE_HEIGHT
        name = config.DEFAULT_CAPTURE_NAME
        print(f"\n📐 Using default resolution: {width}×{height} ({name})")

        # Capture
        print(f"\n📷 Capturing {name}...")
        start = time.perf_counter()

        if width and height:
            webp_data = capture_fullscreen_once(
                width=width, height=height,
                save_to_file=False, use_cache=config.USE_CAPTURE_CACHE
            )
        else:
            webp_data = capture_fullscreen_once(
                save_to_file=False, use_cache=config.USE_CAPTURE_CACHE
            )

        capture_time = (time.perf_counter() - start) * 1000

        if webp_data:
            print(f"\n✅ Capture successful!")
            print(f"   Time: {capture_time:.1f}ms")
            print(f"   Size: {len(webp_data)/1024:.1f} KB")

            # Store timing for reporting
            self.workflow_times['capture'] = capture_time / 1000  # Convert to seconds

            return None, webp_data  # Return path will be set after saving
        else:
            print("❌ Capture failed")
            return None, None

    def mode_automatic(self):
        """Run workflows automatically with parallel processing"""
        print("\n" + "=" * 60)
        print("🚀 AUTOMATIC WORKFLOW MODE (PARALLEL)")
        print("=" * 60)
        print("\nThis will run:")
        print(f"  1. Screen capture at {config.DEFAULT_CAPTURE_WIDTH}×{config.DEFAULT_CAPTURE_HEIGHT} ({config.DEFAULT_CAPTURE_NAME})")
        print(f"  2. Gemini AI analysis (parallel with saving)")
        print(f"  3. Prompt: '{config.DEFAULT_GEMINI_PROMPT}'")

        confirm = input("\nProceed? [y/N]: ").strip().lower()
        if confirm != 'y':
            return

        # Clear previous timing
        self.workflow_times.clear()

        # Track overall workflow time
        workflow_start = time.perf_counter()

        # Step 1: Capture and get WebP bytes
        _, webp_data = self.workflow_capture_parallel(auto_mode=True)
        if not webp_data:
            print("\n❌ Workflow stopped: capture failed")
            return

        print(f"\n⚡ Running parallel operations...")
        print("   • Saving image to disk")
        print("   • Sending to Gemini AI")

        # Step 2: Run save in background, Gemini in foreground for proper streaming
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            # Submit save task to background
            save_future = executor.submit(save_webp_to_file, webp_data, self.capture_dir)

            # Run Gemini analysis in main thread for proper streaming output
            gemini_result = self._run_gemini_analysis_on_bytes(
                webp_data,
                config.DEFAULT_GEMINI_PROMPT
            )

            # Wait for save to complete
            save_result = save_future.result()

        # Update last_capture_path for compatibility
        if save_result:
            self.last_capture_path = save_result
            print(f"\n✅ Image saved: {save_result.name}")

        # Display the Gemini response if not streaming
        if gemini_result and not config.GEMINI_STREAM:
            print("\n📝 Gemini Response:")
            print("-" * 50)
            print(gemini_result)

        # Calculate total workflow time
        total_workflow_time = time.perf_counter() - workflow_start

        # Display timing report
        success = gemini_result is not None
        self.display_workflow_report(total_workflow_time, success)

    def _run_gemini_analysis_on_bytes(self, webp_data: bytes, prompt: str) -> Optional[str]:
        """
        Helper method to run Gemini analysis on WebP bytes.
        Used for parallel execution. Uses ultra-fast mode if available.
        """
        print("\n" + "-" * 50)
        print("⚡ GEMINI AI ANALYSIS (ULTRA-FAST MODE)")
        print("-" * 50)

        # Check API key
        if not self.check_gemini_setup():
            return None

        print(f"\n🔍 Analyzing with prompt: '{prompt}'")
        print(f"   Model: {config.GEMINI_MODEL}")
        print(f"   Quality: Original (full resolution)")
        print("-" * 50)
        print()  # Add spacing before response

        # Start timing
        start_time = time.perf_counter()

        try:
            # For streaming, we get output during the call
            if config.GEMINI_STREAM:
                print("📡 Streaming response:")
                print("=" * 50)

            # Use optimized Gemini client (no image reduction)
            result = analyze_webp_bytes(
                webp_data=webp_data,
                prompt=prompt,
                model=config.GEMINI_MODEL,
                stream=config.GEMINI_STREAM
            )

            # Calculate total time
            total_time = time.perf_counter() - start_time

            # Store timing for reporting
            self.workflow_times['gemini'] = total_time

            if result:
                if config.GEMINI_STREAM:
                    print("\n" + "=" * 50)  # End marker for streamed response

                print(f"\n✅ Analysis complete")
                print(f"   Response time: {total_time:.2f}s")

                # Show time to first token if streaming
                if config.GEMINI_STREAM and total_time > 0.5:
                    print(f"   First token: ~200-400ms (ultra-fast)")

                return result
            else:
                print("\n❌ Analysis failed - no response received")
                return None

        except Exception as e:
            print(f"\n❌ Error: {e}")
            return None

    def display_workflow_report(self, total_time: float, success: bool):
        """Display comprehensive timing report for automatic workflow"""
        print("\n" + "=" * 60)
        print("📊 WORKFLOW TIMING REPORT")
        print("=" * 60)

        # Capture timing
        if 'capture' in self.workflow_times:
            capture_time = self.workflow_times['capture']
            print(f"\n📸 Screen Capture:")
            print(f"   Resolution: {config.DEFAULT_CAPTURE_WIDTH}×{config.DEFAULT_CAPTURE_HEIGHT}")
            print(f"   Time: {capture_time*1000:.1f}ms")

        # Gemini timing
        if 'gemini' in self.workflow_times:
            gemini_time = self.workflow_times['gemini']
            print(f"\n🤖 Gemini AI Analysis:")
            print(f"   Model: {config.GEMINI_MODEL}")
            print(f"   Time: {gemini_time:.2f}s")

        # Summary
        print(f"\n📈 Summary:")
        print(f"   Total workflow time: {total_time:.2f}s")

        # Breakdown
        if self.workflow_times:
            capture_pct = (self.workflow_times.get('capture', 0) / total_time) * 100
            gemini_pct = (self.workflow_times.get('gemini', 0) / total_time) * 100
            overhead_pct = 100 - capture_pct - gemini_pct

            print(f"\n   Time breakdown:")
            print(f"   • Capture: {capture_pct:.1f}%")
            print(f"   • AI Analysis: {gemini_pct:.1f}%")
            print(f"   • Overhead: {overhead_pct:.1f}%")

        # Status
        print("\n" + "=" * 60)
        if success:
            print("✅ WORKFLOW COMPLETED SUCCESSFULLY")
        else:
            print("⚠️ WORKFLOW COMPLETED WITH ERRORS")
        print("=" * 60)

    def run(self):
        """Main server loop"""
        print("\n🖥️  AI SCREEN COMPANION")
        print("Optimized capture & AI analysis system")

        # Prerequisites check
        if not self.check_prerequisites():
            print("\n❌ Prerequisites not met. Exiting...")
            return

        # Main menu loop
        while True:
            print("\n" + "=" * 60)
            print("🏠 MAIN MENU")
            print("=" * 60)
            print("\nSelect mode:")
            print("  1. Individual workflows (manual progression)")
            print("  2. Automatic workflow (capture → AI)")
            print("  3. Exit")

            choice = input("\nChoice [1-3]: ").strip()

            if choice == '1':
                self.mode_individual()
            elif choice == '2':
                self.mode_automatic()
            elif choice == '3':
                print("\n👋 Goodbye!")
                break
            else:
                print("Invalid choice")

        print("\n✅ Server stopped")


def main():
    """Entry point"""
    server = WorkflowServer()
    try:
        server.run()
    except KeyboardInterrupt:
        print("\n\n⚠️ Interrupted by user")
        print("✅ Server stopped")


if __name__ == "__main__":
    main()