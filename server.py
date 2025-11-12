4#!/usr/bin/env python3
"""
Main server application for AI Screen Companion
Manages all functionalities with proper permission checking and performance monitoring
"""
import sys
import time
import os
from pathlib import Path
from typing import Optional, Tuple

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from capture.mac_screencap_once import capture_fullscreen_once, prewarm_capture_system, save_webp_to_file


class CompanionServer:
    """
    Main server class for AI Screen Companion
    
    This server provides a centralized interface for all companion features:
    - Screen capture (currently implemented)
    - Audio recording (planned)
    - Vision processing (planned)
    - Agent control (planned)
    - UI integration (planned)
    
    Architecture:
    - Permission checking before feature access
    - Performance monitoring for all operations
    - Modular design for easy feature addition
    """
    
    def __init__(self):
        self.capture_stats = {
            'count': 0,
            'total_time': 0,
            'min_time': float('inf'),
            'max_time': 0,
            'last_time': 0
        }
        self.permission_granted = False
        
    def check_screen_recording_permission(self) -> bool:
        """Check if screen recording permission is granted"""
        print("\n🔍 Checking Screen Recording Permission...")
        print("-" * 50)
        
        try:
            # Attempt a small test capture
            start = time.perf_counter()
            result = capture_fullscreen_once(
                width=100,
                height=100,
                timeout_sec=2.0,
                use_cache=False
            )
            elapsed = time.perf_counter() - start
            
            if result:
                print("✅ Screen Recording permission is GRANTED")
                print(f"   (Test capture completed in {elapsed*1000:.2f} ms)")
                self.permission_granted = True
                return True
                
        except PermissionError as e:
            print("❌ Screen Recording permission is DENIED")
            print("\nTo grant permission:")
            print("1. Open System Settings")
            print("2. Go to Privacy & Security → Screen Recording")
            print("3. Enable permission for Terminal (or your IDE)")
            print("4. Restart this application")
            self.permission_granted = False
            return False
            
        except Exception as e:
            print(f"⚠️  Unexpected error checking permission: {e}")
            self.permission_granted = False
            return False
    
    def warm_up_capture_system(self) -> bool:
        """Warm up the capture system for optimal performance"""
        print("\n🚀 Warming up ultra-optimized capture system...")
        try:
            start = time.perf_counter()
            prewarm_capture_system()
            elapsed = time.perf_counter() - start
            print(f"✅ Warm-up complete ({elapsed*1000:.2f} ms)")
            print(f"   • Reusable stream objects initialized")
            print(f"   • Direct memory pipeline ready")
            print(f"   • High-priority dispatch queue active")
            return True
        except Exception as e:
            print(f"❌ Warm-up failed: {e}")
            return False
    
    def capture_screenshot(self, width: int = 1920, height: int = 1080) -> Optional[Path]:
        """Capture screenshot with specified dimensions"""
        try:
            # Capture WebP data (timing only the capture, not saving)
            start = time.perf_counter()

            webp_data = capture_fullscreen_once(
                width=width,
                height=height,
                save_to_file=False,  # Don't save during capture
                use_cache=True
            )

            elapsed = time.perf_counter() - start
            self.update_stats(elapsed)

            if webp_data:
                # Save to file (not included in timing)
                result = save_webp_to_file(webp_data)
                file_size = len(webp_data)

                # Get resolution name if it's a common one
                resolution_names = {
                    (640, 480): "VGA",
                    (800, 600): "SVGA",
                    (1024, 768): "XGA",
                    (1366, 768): "HD+",
                    (1280, 720): "HD",
                    (1920, 1080): "Full HD",
                    (2560, 1440): "2K",
                    (3840, 2160): "4K"
                }
                res_name = resolution_names.get((width, height), "Custom")

                print(f"\n📸 Screenshot captured successfully!")
                print(f"   Capture Time: {elapsed*1000:.2f} ms (excluding file save)")
                print(f"   Resolution:   {width}x{height} ({res_name})")
                print(f"   File:         {result}")
                print(f"   Size:         {file_size:,} bytes ({file_size/1024:.1f} KB)")

                # Show performance indicator
                if elapsed < 0.050:
                    print(f"   Speed:        ⚡ Excellent (<50ms)")
                elif elapsed < 0.070:
                    print(f"   Speed:        ✅ Good (<70ms)")
                elif elapsed < 0.090:
                    print(f"   Speed:        👍 Normal (<90ms)")
                else:
                    print(f"   Speed:        ⏱️  Slow (>90ms)")

                return result

            return None

        except Exception as e:
            print(f"\n❌ Capture failed: {e}")
            return None
    
    def get_custom_resolution(self) -> Tuple[int, int]:
        """Get custom resolution from user input"""
        try:
            print("\n📐 Enter custom resolution:")
            width = int(input("   Width (pixels): "))
            height = int(input("   Height (pixels): "))
            
            if width <= 0 or height <= 0:
                print("❌ Invalid dimensions. Using default 1920x1080.")
                return (1920, 1080)
            
            if width > 7680 or height > 4320:
                print("⚠️  Very large resolution requested. This may be slow.")
                
            return (width, height)
            
        except (ValueError, KeyboardInterrupt):
            print("❌ Invalid input. Using default 1920x1080.")
            return (1920, 1080)
    
    def capture_fullscreen(self) -> Optional[Path]:
        """Capture fullscreen at native resolution"""
        try:
            # Capture WebP data (timing only the capture, not saving)
            start = time.perf_counter()

            webp_data = capture_fullscreen_once(
                save_to_file=False,  # Don't save during capture
                use_cache=True
            )

            elapsed = time.perf_counter() - start
            self.update_stats(elapsed)

            if webp_data:
                # Save to file (not included in timing)
                result = save_webp_to_file(webp_data)
                file_size = len(webp_data)

                print(f"\n📸 Fullscreen captured successfully!")
                print(f"   Capture Time: {elapsed*1000:.2f} ms (excluding file save)")
                print(f"   Resolution:   Native")
                print(f"   File:         {result}")
                print(f"   Size:         {file_size:,} bytes ({file_size/1024:.1f} KB)")

                # Show performance indicator
                if elapsed < 0.080:
                    print(f"   Speed:        ⚡ Excellent (<80ms)")
                elif elapsed < 0.120:
                    print(f"   Speed:        ✅ Good (<120ms)")
                else:
                    print(f"   Speed:        ⏱️  Normal (>120ms)")

                return result

            return None

        except Exception as e:
            print(f"\n❌ Capture failed: {e}")
            return None
    
    def update_stats(self, elapsed: float):
        """Update capture statistics"""
        self.capture_stats['count'] += 1
        self.capture_stats['total_time'] += elapsed
        self.capture_stats['last_time'] = elapsed
        self.capture_stats['min_time'] = min(self.capture_stats['min_time'], elapsed)
        self.capture_stats['max_time'] = max(self.capture_stats['max_time'], elapsed)
    
    def show_statistics(self):
        """Display capture statistics"""
        stats = self.capture_stats
        if stats['count'] == 0:
            print("\n📊 No captures recorded yet!")
            return
            
        avg_time = stats['total_time'] / stats['count']
        
        print("\n📊 Capture Statistics")
        print("-" * 50)
        print(f"   Total captures:  {stats['count']}")
        print(f"   Last capture:    {stats['last_time']*1000:.2f} ms")
        print(f"   Average time:    {avg_time*1000:.2f} ms")
        print(f"   Minimum time:    {stats['min_time']*1000:.2f} ms")
        print(f"   Maximum time:    {stats['max_time']*1000:.2f} ms")
        
        # Cache benefit analysis
        if stats['count'] > 1:
            cache_benefit = (stats['max_time'] - avg_time) / stats['max_time'] * 100
            if cache_benefit > 20:
                print(f"   Cache benefit:   ~{cache_benefit:.0f}% faster after warm-up")
    
    def show_menu(self):
        """Display main menu"""
        print("\n🖥️  AI Screen Companion Server")
        print("=" * 50)
        
        if self.permission_granted:
            print("✅ Screen Recording Permission: GRANTED")
        else:
            print("❌ Screen Recording Permission: DENIED")
            
        print("\nAvailable Commands:")
        print("-" * 50)
        
        if self.permission_granted:
            print("📸 Capture Options:")
            print("   1 - Capture 640x480 (VGA)")
            print("   2 - Capture 800x600 (SVGA)")
            print("   3 - Capture 1024x768 (XGA)")
            print("   4 - Capture 1366x768 (HD+)")
            print("   5 - Capture 1280x720 (HD)")
            print("   6 - Capture 1920x1080 (Full HD)")
            print("   7 - Capture 2560x1440 (2K)")
            print("   8 - Capture 3840x2160 (4K)")
            print("   f - Capture fullscreen (native resolution)")
            print("   c - Custom resolution")
            print("   s - Show capture statistics")
            print()
        
        print("🔧 System:")
        print("   p - Check permissions again")
        print("   h - Show this help menu")
        print("   q - Quit")
        
        # Future menu items placeholder
        # TODO: Enable these sections as features are implemented
        if False:  # Will be enabled when features are added
            print("\n🎙️  Audio:")
            print("   a - Audio capture (coming soon)")
            print("\n👁️  Vision:")
            print("   v - Vision processing (coming soon)")
            print("\n🤖 Agent:")
            print("   g - Agent control (coming soon)")
            print("\n🎨 UI:")
            print("   u - UI controls (coming soon)")
        
        print("-" * 50)
    
    def run(self):
        """Main server loop"""
        print("\n🚀 Starting AI Screen Companion Server...")
        print("=" * 70)
        
        # Step 1: Check permissions
        if not self.check_screen_recording_permission():
            print("\n⚠️  Cannot proceed without Screen Recording permission.")
            print("Please grant permission and restart the server.")
            return
        
        # Step 2: Warm up capture system
        if not self.warm_up_capture_system():
            print("\n⚠️  Failed to initialize capture system.")
            return
        
        # Step 3: Show menu and start command loop
        self.show_menu()
        
        while True:
            try:
                cmd = input("\n> ").strip().lower()
                
                if cmd == 'q':
                    print("\n👋 Shutting down server...")
                    break
                    
                elif cmd == 'h':
                    self.show_menu()
                    
                elif cmd == 'p':
                    self.check_screen_recording_permission()
                    
                elif cmd == '1' and self.permission_granted:
                    self.capture_screenshot(640, 480)
                    
                elif cmd == '2' and self.permission_granted:
                    self.capture_screenshot(800, 600)
                    
                elif cmd == '3' and self.permission_granted:
                    self.capture_screenshot(1024, 768)

                elif cmd == '4' and self.permission_granted:
                    self.capture_screenshot(1366, 768)

                elif cmd == '5' and self.permission_granted:
                    self.capture_screenshot(1280, 720)

                elif cmd == '6' and self.permission_granted:
                    self.capture_screenshot(1920, 1080)

                elif cmd == '7' and self.permission_granted:
                    self.capture_screenshot(2560, 1440)

                elif cmd == '8' and self.permission_granted:
                    self.capture_screenshot(3840, 2160)
                    
                elif cmd == 'c' and self.permission_granted:
                    width, height = self.get_custom_resolution()
                    self.capture_screenshot(width, height)
                    
                elif cmd == 'f' and self.permission_granted:
                    self.capture_fullscreen()
                    
                elif cmd == 's' and self.permission_granted:
                    self.show_statistics()
                    
                elif cmd in ['1', '2', '3', '4', '5', '6', '7', '8', 'c', 'f', 's'] and not self.permission_granted:
                    print("❌ Screen Recording permission required for capture functions.")
                    print("   Use 'p' to check permissions again.")
                    
                else:
                    print("❓ Unknown command. Type 'h' for help.")
                    
            except KeyboardInterrupt:
                print("\n\n👋 Interrupted. Shutting down server...")
                break
                
            except Exception as e:
                print(f"\n⚠️  Error: {e}")
                print("Type 'h' for help or 'q' to quit.")
        
        print("\n✅ Server stopped successfully.")
        
        # Show final statistics if any captures were made
        if self.capture_stats['count'] > 0:
            self.show_statistics()


def main():
    """Entry point"""
    server = CompanionServer()
    server.run()


if __name__ == "__main__":
    main()
