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

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from capture.mac_screencap_once import capture_fullscreen_once, prewarm_capture_system, save_webp_to_file
from vision.gemini_client import analyze_latest_capture_inline_sync
import config


class WorkflowServer:
    """Workflow-based server for screen capture and AI analysis"""

    def __init__(self):
        self.permission_granted = False
        self.last_capture_path = None
        self.capture_dir = Path(config.CAPTURE_DIR)

    def check_prerequisites(self) -> bool:
        """Run all prerequisite checks"""
        print("\n" + "=" * 60)
        print("🔍 RUNNING PREREQUISITES CHECK")
        print("=" * 60)

        # 1. Check screen recording permission
        if not self.check_screen_permission():
            return False

        # 2. Check Gemini API key
        self.check_gemini_setup()

        # 3. Warm up capture system
        self.warm_up_system()

        print("\n✅ Prerequisites check complete")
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
        """Warm up capture system"""
        if config.WARM_UP_ON_START:
            print("\n🚀 Warming up capture system...")
            try:
                start = time.perf_counter()
                prewarm_capture_system()
                elapsed = (time.perf_counter() - start) * 1000
                print(f"   ✅ System ready ({elapsed:.1f}ms)")
            except Exception as e:
                print(f"   ⚠️ Warm-up failed: {e}")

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

        try:
            result = analyze_latest_capture_inline_sync(
                prompt=prompt,
                captures_dir=str(self.capture_dir),
                model=config.GEMINI_MODEL,
                stream=config.GEMINI_STREAM
            )

            if result:
                print("\n✅ Analysis complete")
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

    def mode_automatic(self):
        """Run workflows automatically in sequence"""
        print("\n" + "=" * 60)
        print("🚀 AUTOMATIC WORKFLOW MODE")
        print("=" * 60)
        print("\nThis will run:")
        print(f"  1. Screen capture at {config.DEFAULT_CAPTURE_WIDTH}×{config.DEFAULT_CAPTURE_HEIGHT} ({config.DEFAULT_CAPTURE_NAME})")
        print(f"  2. Gemini AI analysis with prompt: '{config.DEFAULT_GEMINI_PROMPT}'")

        confirm = input("\nProceed? [y/N]: ").strip().lower()
        if confirm != 'y':
            return

        # Step 1: Capture with auto_mode=True
        capture_path = self.workflow_capture(auto_mode=True)
        if not capture_path:
            print("\n❌ Workflow stopped: capture failed")
            return

        print(f"\n⏳ Proceeding to AI analysis...")
        time.sleep(config.AUTO_WORKFLOW_DELAY)  # Brief pause for clarity

        # Step 2: Analyze with auto_mode=True
        success = self.workflow_gemini(auto_mode=True)

        if success:
            print("\n" + "=" * 60)
            print("✅ AUTOMATIC WORKFLOW COMPLETE")
            print("=" * 60)
        else:
            print("\n⚠️ Workflow completed with errors")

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