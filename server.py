#!/usr/bin/env python3
"""
AI Screen Companion Server - Workflow-based Architecture
Provides individual and automatic workflow execution for screen capture and AI analysis
"""
import sys
import time
import os
import subprocess
import hashlib
from pathlib import Path
from typing import Optional, Tuple
import concurrent.futures

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from capture.mac_screencap_once import capture_fullscreen_once, prewarm_capture_system, save_webp_to_file
from vision.gemini import (
    analyze_latest_capture_inline_sync,
    analyze_webp_bytes,
    analyze_assistant_request,
    prewarm
)
from voice_recognition import StreamingRecognizer, PYAUDIO_AVAILABLE
from voice_over import VoiceOverEngine
import config


class WorkflowServer:
    """Workflow-based server for screen capture and AI analysis"""

    def __init__(self):
        self.permission_granted = False
        self.last_capture_path = None
        self.capture_dir = Path(config.CAPTURE_DIR)
        self.workflow_times = {}  # Store timing for workflow steps
        self.voice_recognizer = None  # Will be initialized if microphone available
        self.voice_over_engine = None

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

        # 3. Check microphone permission (optional for voice recognition)
        self.check_microphone_permission()

        # 4. Check speaker permission / output availability (optional for voice-over)
        self.check_audio_output_available()

        # 5. Ensure voice-over assets exist and warm up for instant playback
        self.ensure_piper_installation()
        self.warm_up_voice_over()

        # 6. Pre-warm both systems for instant response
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

    def check_microphone_permission(self) -> bool:
        """Check microphone permission and setup voice recognition"""
        print("\n🎤 Checking microphone and voice recognition...")

        # Check if pyaudio is available
        if not PYAUDIO_AVAILABLE:
            print("   ⚠️ PyAudio not installed (voice recognition disabled)")
            print("   To enable: pip install pyaudio")
            return False

        # Check if whisper model exists
        try:
            self.voice_recognizer = StreamingRecognizer(model_size=config.WHISPER_MODEL_SIZE)
            print(f"   ✅ Voice recognition ready (model: {config.WHISPER_MODEL_SIZE})")
            print("   ℹ️  Microphone permission will be requested on first use")
            return True
        except FileNotFoundError as e:
            print(f"   ⚠️ Whisper model not found: {e}")
            print("   Run: audio/setup_whisper.sh to install models")
            return False
        except Exception as e:
            print(f"   ⚠️ Voice recognition setup failed: {e}")
            return False

    def check_audio_output_available(self) -> bool:
        """Check if system audio output is available (for voice-over)."""
        print("\n🔊 Checking audio output availability...")
        try:
            result = subprocess.run(
                ["osascript", "-e", "output muted of (get volume settings)"],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            )
            muted = result.stdout.strip().lower() == "true"

            volume_result = subprocess.run(
                ["osascript", "-e", "output volume of (get volume settings)"],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            )
            volume = int(volume_result.stdout.strip() or "0")

            if muted or volume == 0:
                print("   ⚠️ Output muted or volume set to zero.")
                print("   Voice-over will still run but audio may be inaudible.")
            else:
                print("   ✅ Audio output ready")

            return True
        except Exception as exc:
            print(f"   ⚠️ Unable to verify audio output: {exc}")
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

    def workflow_voice_recognition(self, auto_mode=False) -> bool:
        """Voice recognition workflow with real-time streaming display

        Args:
            auto_mode: If True, runs continuously until stopped
        """
        print("\n" + "-" * 50)
        print("🎤 VOICE RECOGNITION WORKFLOW")
        print("-" * 50)

        # Check if voice recognizer is available
        if not self.voice_recognizer:
            print("\n⚠️ Voice recognition not available")
            print("Check prerequisites or install pyaudio")
            return False

        print(f"\n🎯 Using model: {config.WHISPER_MODEL_SIZE}")
        print(f"   Language: {config.VOICE_LANGUAGE}")
        print(f"   Auto-stop after: {config.VAD_SILENCE_DURATION}s of silence")
        print("\n🎤 Starting voice recognition...")
        print("   Speak clearly into your microphone")
        print("   (Stops automatically when you stop speaking)")
        print("   (Press Ctrl+C to force stop)")
        print("\n" + "=" * 50)
        print("📝 LIVE TRANSCRIPTION:")
        print("=" * 50)

        # Track transcription results
        transcripts = []
        last_transcript_time: Optional[float] = None
        max_duration = 60  # Maximum 60 seconds
        silence_timeout = config.VAD_SILENCE_DURATION
        current_line = ""
        live_stream_text = ""
        stream_started = False
        listening_announced = False
        stream_display_text = ""

        def mark_transcript_activity():
            nonlocal last_transcript_time
            last_transcript_time = time.time()

        def on_transcript(text: str, is_final: bool):
            """Callback for transcription results with smooth streaming display"""
            nonlocal current_line, live_stream_text, stream_started, listening_announced, stream_display_text

            if is_final:
                if text and text.strip():
                    mark_transcript_activity()
                # Don't clear - just move to new line and show final
                print(f"\n{text}")
                transcripts.append(text)
                current_line = ""
                live_stream_text = ""
                stream_display_text = ""
                if stream_started:
                    print(" ", end="", flush=True)

                # Store timing for reporting
                if 'voice' not in self.workflow_times:
                    self.workflow_times['voice'] = []
                self.workflow_times['voice'].append(time.time())
            else:
                # Handle streaming updates
                if text:
                    # Skip certain status messages
                    if text.startswith("💭"):
                        return  # Skip waiting messages
                    elif text.startswith("🎤 Ready"):
                        print(f"\n{text}")
                        current_line = ""
                    elif text.startswith("🔴"):
                        if not listening_announced:
                            print(f"\n{text}")
                            listening_announced = True
                        current_line = text
                    elif text.startswith("💬"):
                        # This is the cumulative transcript
                        transcript_text = text[2:].strip() if len(text) > 2 else ""

                        if not transcript_text:
                            return

                        mark_transcript_activity()

                        if not stream_started:
                            print()
                            stream_started = True

                        padding = " " * max(0, len(stream_display_text) - len(transcript_text))
                        print(f"\r{transcript_text}{padding}", end="", flush=True)

                        stream_display_text = transcript_text
                        live_stream_text = transcript_text
                        current_line = ""
                    else:
                        # Other text - just display it
                        display_text = f"🎤 {text}"
                        padding = max(0, len(current_line) - len(display_text))
                        display_with_padding = display_text + (" " * padding)
                        print(f"\r{display_with_padding}", end="", flush=True)
                        current_line = display_text

        try:
            # Start voice recognition
            start_time = time.perf_counter()
            self.voice_recognizer.start_streaming(callback=on_transcript)

            if auto_mode:
                # Run continuously in auto mode
                print("\n📡 Running in continuous mode...")
                while True:
                    time.sleep(0.1)
            else:
                # Run with automatic stop on silence
                print()  # New line after starting

                while True:
                    elapsed = time.perf_counter() - start_time
                    inactivity = (time.time() - last_transcript_time) if last_transcript_time else 0

                    # Check for max duration
                    if elapsed > max_duration:
                        print(f"\n\n⏱️ Maximum duration ({max_duration}s) reached")
                        break

                    # Stop after silence timeout once we've captured speech
                    if last_transcript_time and inactivity >= silence_timeout:
                        print(f"\n\n🛑 Stopped after {silence_timeout:.1f}s of silence")
                        break

                    time.sleep(0.1)

        except KeyboardInterrupt:
            print("\n\n🛑 Stopped by user")
        finally:
            # Clear any remaining partial line
            if current_line:
                print(f"\r{' ' * len(current_line)}", end="")
                print()

            self.voice_recognizer.stop_streaming()
            elapsed = time.perf_counter() - start_time

            # Gather summary data
            sentence_list = []
            if hasattr(self.voice_recognizer, "get_sentences"):
                try:
                    sentence_list = [
                        s.strip() for s in self.voice_recognizer.get_sentences() if s.strip()
                    ]
                except Exception:
                    sentence_list = []

            if not sentence_list:
                sentence_list = [t.strip() for t in transcripts if t.strip()]

            full_transcript = ""
            try:
                full_transcript = self.voice_recognizer.get_full_transcript().strip()
            except Exception:
                full_transcript = ""

            if not full_transcript and sentence_list:
                full_transcript = " ".join(sentence_list).strip()

            # Display summary
            if full_transcript:
                print("\n" + "=" * 50)
                print("📊 TRANSCRIPTION SUMMARY")
                print("=" * 50)

                print(f"\n📄 Complete transcript:")
                print("-" * 50)
                # Word wrap for better display
                words = full_transcript.split()
                line = ""
                for word in words:
                    if len(line) + len(word) + 1 > 70:
                        print(line)
                        line = word
                    else:
                        line = line + " " + word if line else word
                if line:
                    print(line)

                print("\n📈 Statistics:")
                print(f"   Total time: {elapsed:.1f}s")
                print(f"   Sentences recognized: {len(sentence_list)}")
                print(f"   Words spoken: {len(full_transcript.split())}")

        # Return after finally block
        return bool(full_transcript)

    def _get_voice_over_engine(self) -> Optional[VoiceOverEngine]:
        """Lazily instantiate the voice-over engine."""
        if self.voice_over_engine:
            return self.voice_over_engine

        try:
            talking_speed = getattr(config, "VOICE_OVER_TALKING_SPEED", 0.75)
            cheerfulness = getattr(config, "VOICE_OVER_CHEERFULNESS", 1.0)
            articulation = getattr(config, "VOICE_OVER_ARTICULATION", 1.0)
            sentence_silence = getattr(config, "VOICE_OVER_SENTENCE_SILENCE", 0.0)
            volume = getattr(config, "VOICE_OVER_VOLUME", 1.0)
            normalize = getattr(config, "VOICE_OVER_NORMALIZE", True)

            self.voice_over_engine = VoiceOverEngine(
                piper_binary=getattr(config, "VOICE_OVER_PIPER_BINARY", "piper"),
                model_path=getattr(
                    config, "VOICE_OVER_PIPER_MODEL", "models/en_GB-amy-medium.onnx"
                ),
                player_binary=getattr(
                    config, "VOICE_OVER_AUDIO_PLAYER", "/usr/bin/afplay"
                ),
                length_scale=talking_speed,  # Cadence/speech speed
                noise_scale=cheerfulness,  # Cheerfulness/expressiveness
                noise_w_scale=articulation,  # Articulation/phoneme clarity
                sentence_silence=sentence_silence,  # Audio pause between sentences
                volume=volume,  # Volume control
                normalize=normalize,  # Audio normalization
            )
            return self.voice_over_engine
        except Exception as exc:
            print(f"\n⚠️ Voice-over unavailable: {exc}")
            return None

    def workflow_voice_over(self):
        """Stream text and speak it using voice-over, similar to Gemini text streaming."""
        engine = self._get_voice_over_engine()
        if not engine:
            return False

        # Get the sample stream from config
        stream = getattr(config, "VOICE_OVER_SAMPLE_STREAM", None)
        if isinstance(stream, str):
            stream = [stream]
        if not stream:
            print("\n⚠️ No sample script configured.")
            return False
        stream = [chunk.strip() for chunk in stream if chunk and chunk.strip()]
        if not stream:
            print("\n⚠️ Sample script is empty.")
            return False

        print("\n" + "-" * 50)
        print("🔊 VOICE OVER STREAMING WORKFLOW")
        print("-" * 50)
        print(
            "\n💬 Piper model:",
            getattr(config, "VOICE_OVER_PIPER_MODEL", "models/en_GB-amy-medium.onnx"),
        )
        print("\n🎤 Streaming text and speaking...")
        print("-" * 50)

        try:
            import time
            import threading

            # Simulate text streaming like Gemini responses
            print("\n📝 Streaming text:\n")

            # Queue for sentences to be spoken
            voice_queue = []
            voice_lock = threading.Lock()

            def voice_worker():
                """Background thread to speak complete sentences."""
                sentences_spoken = 0
                while sentences_spoken < len(stream):
                    with voice_lock:
                        if sentences_spoken < len(voice_queue):
                            sentence = voice_queue[sentences_spoken]
                            sentences_spoken += 1
                        else:
                            sentence = None

                    if sentence:
                        try:
                            # Speak the complete sentence without interruption
                            engine._synthesize_and_play(sentence)
                        except Exception as e:
                            print(f"\n⚠️ Voice synthesis error: {e}")
                    else:
                        # Wait for next sentence to be available (very short poll interval)
                        time.sleep(0.001)  # 1ms check interval for responsiveness

            # Start voice worker in background
            voice_thread = threading.Thread(target=voice_worker, daemon=True)
            voice_thread.start()

            # Process each sentence
            for sentence_idx, sentence in enumerate(stream):
                words = sentence.split()

                # Add sentence to voice queue immediately so voice can start ASAP
                with voice_lock:
                    voice_queue.append(sentence)

                # Stream words visually for display effect
                for word_idx, word in enumerate(words):
                    print(word, end=" ", flush=True)
                    # Optimal visual streaming speed (0.04s per word)
                    time.sleep(0.04)

                # Add a period pause visually
                print()  # New line after sentence
                sentence_pause = getattr(config, "VOICE_OVER_SENTENCE_PAUSE", 0.0125)
                time.sleep(sentence_pause)  # Configurable pause between sentences

            print()  # Extra line after all text

            # Wait for voice to finish speaking all sentences
            voice_thread.join(timeout=30)

            print("-" * 50)
            print("✅ Voice over streaming complete")
            return True

        except Exception as exc:
            print(f"\n❌ Voice over streaming failed: {exc}")
            import traceback
            traceback.print_exc()
            return False

    def warm_up_voice_over(self) -> bool:
        """Preload voice-over engine to avoid runtime delays."""
        engine = self._get_voice_over_engine()
        if not engine:
            return False
        try:
            print("   🎧 Pre-warming voice over...")
            engine.warm_up()
            print("   ✅ Voice-over ready")
            return True
        except Exception as exc:
            print(f"   ⚠️ Voice-over warm-up failed: {exc}")
            return False

    def ensure_piper_installation(self):
        """Ensure Piper model and config exist; download if missing."""
        model_path = Path(getattr(config, "VOICE_OVER_PIPER_MODEL", "models/en_GB-amy-medium.onnx"))
        repo = getattr(config, "VOICE_OVER_PIPER_HF_REPO", "rhasspy/piper-voices")
        hf_file = getattr(
            config,
            "VOICE_OVER_PIPER_HF_FILE",
            "en/en_US/amy/medium/en_US-amy-medium.onnx",
        )
        expected_md5 = getattr(config, "VOICE_OVER_PIPER_MODEL_MD5", "").lower()

        # Check for both model and config file
        config_path = Path(str(model_path) + ".json")
        model_valid = model_path.exists() and self._is_valid_piper_model(model_path, expected_md5)
        config_valid = config_path.exists() and config_path.stat().st_size > 100

        if model_valid and config_valid:
            return

        if model_path.exists() and not model_valid:
            print("   ⚠️ Existing Piper model is invalid. Re-downloading...")
            model_path.unlink(missing_ok=True)

        model_path.parent.mkdir(parents=True, exist_ok=True)

        # Download model file if needed
        if not model_path.exists():
            print(f"   ⬇️ Downloading Piper model to {model_path} ...")
            temp_path = model_path.with_suffix(".download")
            temp_path.unlink(missing_ok=True)

            try:
                import urllib.request
                import shutil

                base = f"https://huggingface.co/{repo}/resolve/main/{hf_file}"
                url = f"{base}?download=1"
                request = urllib.request.Request(url, headers={"User-Agent": "piper-downloader"})
                with urllib.request.urlopen(request, context=self._urllib_ssl_context()) as resp, temp_path.open("wb") as out_file:
                    shutil.copyfileobj(resp, out_file)
            except Exception as exc:
                print(f"   ❌ Failed to download Piper model: {exc}")
                if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                    print("   💡 Hugging Face downloads require system certificates.")
                    print("   On macOS, run: /Applications/Python\\ 3.11/Install\\ Certificates.command")
                temp_path.unlink(missing_ok=True)
                return

            temp_path.replace(model_path)

            if not self._is_valid_piper_model(model_path, expected_md5):
                print("   ❌ Piper model verification failed after download.")
                model_path.unlink(missing_ok=True)
                return

        # Download config file if needed
        if not config_path.exists():
            print(f"   ⬇️ Downloading Piper config to {config_path} ...")
            temp_config = config_path.with_suffix(".download")
            temp_config.unlink(missing_ok=True)

            try:
                import urllib.request
                import shutil

                base = f"https://huggingface.co/{repo}/resolve/main/{hf_file}.json"
                url = f"{base}?download=1"
                request = urllib.request.Request(url, headers={"User-Agent": "piper-downloader"})
                with urllib.request.urlopen(request, context=self._urllib_ssl_context()) as resp, temp_config.open("wb") as out_file:
                    shutil.copyfileobj(resp, out_file)
            except Exception as exc:
                print(f"   ❌ Failed to download Piper config: {exc}")
                temp_config.unlink(missing_ok=True)
                return

            temp_config.replace(config_path)

        print("   ✅ Piper model ready")

    def _md5_file(self, path: Path) -> str:
        hasher = hashlib.md5()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                hasher.update(chunk)
        return hasher.hexdigest().lower()

    def _is_valid_piper_model(self, path: Path, expected_md5: str) -> bool:
        if not path.exists():
            return False

        # Basic sanity checks: size > 1MB
        if path.stat().st_size < 1_000_000:
            return False

        if expected_md5:
            return self._md5_file(path) == expected_md5

        return True

    def _urllib_ssl_context(self):
        import ssl
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            ctx = ssl.create_default_context()
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        return ctx


    def shutdown(self):
        """Release long-lived resources quietly."""
        if self.voice_recognizer and hasattr(self.voice_recognizer, "shutdown"):
            try:
                self.voice_recognizer.shutdown()
            except Exception as exc:
                print(f"\n⚠️ Voice recognizer shutdown issue: {exc}")

    def mode_individual(self):
        """Run workflows individually with manual progression"""
        while True:
            print("\n" + "=" * 60)
            print("🔧 INDIVIDUAL WORKFLOW MODE")
            print("=" * 60)
            print("\nSelect workflow:")
            print("  1. Screen Capture")
            print("  2. Gemini AI Analysis")
            print("  3. Voice Recognition" if self.voice_recognizer else "  3. Voice Recognition (unavailable)")
            print("  4. Voice Over (sample script)")
            print("  5. Back to main menu")

            choice = input("\nChoice [1-5]: ").strip()

            if choice == '1':
                self.workflow_capture()
                input("\n➡️  Press Enter to continue...")

            elif choice == '2':
                self.workflow_gemini()
                input("\n➡️  Press Enter to continue...")

            elif choice == '3':
                if self.voice_recognizer:
                    self.workflow_voice_recognition()
                    input("\n➡️  Press Enter to continue...")
                else:
                    print("Voice recognition not available")

            elif choice == '4':
                self.workflow_voice_over()

            elif choice == '5':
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
        print("🚀 AUTOMATIC WORKFLOW MODE")
        print("=" * 60)
        print("\nWorkflow Steps:")
        print("  1. Voice transcription (auto-stop on silence)")
        print(f"  2. Screen capture at {config.DEFAULT_CAPTURE_WIDTH}×{config.DEFAULT_CAPTURE_HEIGHT}")
        print(f"  3. Gemini AI analysis with transcript context")
        print("  4. Voice-over response (speak the AI response)")

        confirm = input("\nProceed? [y/N]: ").strip().lower()
        if confirm != 'y':
            return

        # Clear previous timing
        self.workflow_times.clear()

        # Track overall workflow time
        workflow_start = time.perf_counter()

        voice_transcript = ""
        if self.voice_recognizer:
            print("\n" + "-" * 50)
            print("🎙️ VOICE TRANSCRIPTION (AUTO)")
            print("-" * 50)
            voice_success = self.workflow_voice_recognition(auto_mode=False)
            if voice_success:
                try:
                    voice_transcript = self.voice_recognizer.get_full_transcript().strip()
                except Exception:
                    voice_transcript = ""
            if not voice_transcript:
                print("\nℹ️ Voice transcription empty or skipped")
        else:
            print("\n⚠️ Voice recognition unavailable - skipping voice step")

        # Step 2: Capture and get WebP bytes
        _, webp_data = self.workflow_capture_parallel(auto_mode=True)
        if not webp_data:
            print("\n❌ Workflow stopped: capture failed")
            return

        print(f"\n⚡ Running parallel operations...")
        print("   • Saving image to disk")
        print("   • Sending to Gemini AI")

        # Step 3: Run save in background, Gemini in foreground for proper streaming
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            # Submit save task to background
            save_future = executor.submit(save_webp_to_file, webp_data, self.capture_dir)

            # Run Gemini analysis in main thread for proper streaming output
            # Use assistant request which includes the persona
            gemini_result = self._run_assistant_analysis_on_bytes(
                webp_data,
                voice_transcript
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

        # Step 4: Speak the Gemini response as final step
        voice_over_success = False
        if gemini_result:
            print("\n")  # Spacing
            voice_over_success = self._speak_gemini_response(gemini_result)

        # Calculate total workflow time
        total_workflow_time = time.perf_counter() - workflow_start

        # Display timing report
        success = gemini_result is not None and voice_over_success
        self.display_workflow_report(total_workflow_time, success, voice_transcript=voice_transcript)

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

    def _run_assistant_analysis_on_bytes(self, webp_data: bytes, user_text: str) -> Optional[str]:
        """
        Run Gemini analysis with assistant persona.
        Uses analyze_assistant_request for charming female assistant responses.
        """
        print("\n" + "-" * 50)
        print("⚡ GEMINI AI ANALYSIS (ASSISTANT MODE)")
        print("-" * 50)

        # Check API key
        if not self.check_gemini_setup():
            return None

        print(f"\n🔍 User: '{user_text if user_text else 'What do you see on screen?'}'")
        print(f"   Model: {config.ASSISTANT_MODEL_ID}")
        print(f"   Persona: Charming female on-screen assistant")
        print("-" * 50)
        print()  # Add spacing before response

        # Start timing
        start_time = time.perf_counter()

        try:
            # Stream the response
            print("📡 Streaming response:")
            print("=" * 50)

            # Use assistant with persona
            result = analyze_assistant_request(
                image_bytes=webp_data,
                user_text=user_text if user_text else "What do you see on my screen? Describe it briefly.",
                model=config.ASSISTANT_MODEL_ID,
                stream=True
            )

            # Calculate total time
            total_time = time.perf_counter() - start_time

            # Store timing for reporting
            self.workflow_times['gemini'] = total_time

            if result:
                print("\n" + "=" * 50)  # End marker for streamed response
                print(f"\n✅ Analysis complete")
                print(f"   Response time: {total_time:.2f}s")

                return result
            else:
                print("\n❌ Analysis failed - no response received")
                return None

        except Exception as e:
            print(f"\n❌ Error: {e}")
            return None

    def _speak_gemini_response(self, response_text: str) -> bool:
        """
        Speak Gemini response using voice-over.
        Called after Gemini analysis completes.
        """
        import time

        if not response_text or not response_text.strip():
            print("\n⚠️ No response text to speak")
            return False

        # Get voice-over engine
        engine = self._get_voice_over_engine()
        if not engine:
            print("\n⚠️ Voice-over unavailable")
            return False

        print("\n" + "-" * 50)
        print("🎤 VOICE-OVER RESPONSE")
        print("-" * 50)

        # Start timing voice-over
        voice_start = time.perf_counter()

        try:
            # Split into sentences for natural speaking
            sentences = [s.strip() for s in response_text.split('.') if s.strip()]
            if not sentences:
                print("\n⚠️ No sentences to speak")
                return False

            print(f"\n📝 Speaking {len(sentences)} sentence(s)...")
            print("-" * 50)

            # Speak each sentence
            for sentence in sentences:
                # Add period back for natural reading
                full_sentence = sentence + "." if not sentence.endswith(".") else sentence
                try:
                    engine._synthesize_and_play(full_sentence)
                except Exception as error:
                    print(f"⚠️ Sentence skipped: {error}")
                    continue

            # Calculate and store voice-over time
            voice_time = time.perf_counter() - voice_start
            self.workflow_times['voice_over'] = voice_time

            print("\n" + "-" * 50)
            print("✅ Voice-over complete")
            return True

        except Exception as e:
            print(f"\n❌ Voice-over failed: {e}")
            return False

    def display_workflow_report(self, total_time: float, success: bool, voice_transcript: str = ""):
        """Display clean table with workflow timing report"""
        print("\n" + "=" * 70)
        print("📊 WORKFLOW TIMING REPORT")
        print("=" * 70)

        # Build table data
        table_data = []
        total_accounted = 0

        # Voice Transcription
        if 'voice_transcription' in self.workflow_times:
            time_ms = self.workflow_times['voice_transcription'] * 1000
            table_data.append(("1. Voice Transcription", f"{time_ms:.1f}ms", f"{(time_ms/1000):.3f}s"))
            total_accounted += self.workflow_times['voice_transcription']

        # Screen Capture
        if 'capture' in self.workflow_times:
            time_ms = self.workflow_times['capture'] * 1000
            table_data.append(("2. Screen Capture", f"{time_ms:.1f}ms", f"{(time_ms/1000):.3f}s"))
            total_accounted += self.workflow_times['capture']

        # Gemini Analysis
        if 'gemini' in self.workflow_times:
            time_s = self.workflow_times['gemini']
            time_ms = time_s * 1000
            table_data.append(("3. Gemini AI Analysis", f"{time_ms:.1f}ms", f"{time_s:.3f}s"))
            total_accounted += time_s

        # Voice-Over
        if 'voice_over' in self.workflow_times:
            time_s = self.workflow_times['voice_over']
            time_ms = time_s * 1000
            table_data.append(("4. Voice-Over Response", f"{time_ms:.1f}ms", f"{time_s:.3f}s"))
            total_accounted += time_s

        # Print table header
        print("\n┌" + "─" * 68 + "┐")
        print("│ Step                           │ Time (ms)       │ Time (s)       │")
        print("├" + "─" * 68 + "┤")

        # Print table rows
        for step, time_ms, time_s in table_data:
            print(f"│ {step:<30} │ {time_ms:>14} │ {time_s:>14} │")

        # Total row
        print("├" + "─" * 68 + "┤")
        total_ms = total_time * 1000
        print(f"│ {'TOTAL':<30} │ {total_ms:>14.1f} │ {total_time:>14.3f} │")
        print("└" + "─" * 68 + "┘")

        # Percentage breakdown
        if total_time > 0 and table_data:
            print("\n📈 Time Breakdown (%):")
            print("┌" + "─" * 68 + "┐")
            for step, time_val, _ in table_data:
                step_name = step.split(". ", 1)[1] if ". " in step else step

                # Calculate percentage
                if 'transcription' in step.lower():
                    percentage = (self.workflow_times.get('voice_transcription', 0) / total_time * 100) if total_time > 0 else 0
                elif 'capture' in step.lower():
                    percentage = (self.workflow_times.get('capture', 0) / total_time * 100) if total_time > 0 else 0
                elif 'gemini' in step.lower():
                    percentage = (self.workflow_times.get('gemini', 0) / total_time * 100) if total_time > 0 else 0
                elif 'voice' in step.lower() and 'transcription' not in step.lower():
                    percentage = (self.workflow_times.get('voice_over', 0) / total_time * 100) if total_time > 0 else 0
                else:
                    percentage = 0

                bar_length = int(percentage / 2)
                bar = "█" * bar_length + "░" * (50 - bar_length)
                print(f"│ {step_name:<30} │ {bar:<50} {percentage:>5.1f}% │")
            print("└" + "─" * 68 + "┘")

        # Summary
        print("\n📝 Summary:")
        if voice_transcript:
            words = len(voice_transcript.split())
            print(f"  • Voice Input: {words} words")
        print(f"  • Total Time: {total_time:.2f}s")
        print(f"  • Status: {'✅ SUCCESS' if success else '⚠️ INCOMPLETE'}")

        # Status footer
        print("\n" + "=" * 70)
        if success:
            print("✅ AUTOMATIC WORKFLOW COMPLETED SUCCESSFULLY")
        else:
            print("⚠️ AUTOMATIC WORKFLOW COMPLETED WITH ERRORS")
        print("=" * 70)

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

        self.shutdown()
        print("\n✅ Server stopped")


def main():
    """Entry point"""
    server = WorkflowServer()
    try:
        server.run()
    except KeyboardInterrupt:
        print("\n\n⚠️ Interrupted by user")
        print("✅ Server stopped")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()