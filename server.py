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
import threading
import queue
import io
from pathlib import Path
from typing import Optional, Tuple
import concurrent.futures

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from capture.mac_screencap_once import capture_fullscreen_once, prewarm_capture_system, save_webp_to_file, cleanup_old_captures, BackgroundCaptureLoop
from vision.gemini import (
    analyze_latest_capture_inline_sync,
    analyze_webp_bytes,
    analyze_assistant_request,
    summarize_conversation,
    prewarm
)
from voice_recognition import StreamingRecognizer, PYAUDIO_AVAILABLE, APPLE_SPEECH_AVAILABLE, get_speech_engine_info
from voice_over import VoiceOverEngine
from memory import ConversationMemory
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
        self.background_capture = None  # Background capture loop for automatic workflow
        # Conversation memory with async Gemini summarization
        self.memory = ConversationMemory(summarizer_fn=summarize_conversation)

    def check_prerequisites(self) -> bool:
        """Run all prerequisite checks with a live-updating status table."""
        requirements = [
            {
                "id": 1,
                "name": "Screen recording permission",
                "required": True,
                "runner": self.check_screen_permission,
            },
            {
                "id": 2,
                "name": "Gemini API configuration",
                "required": False,
                "runner": self.check_gemini_setup,
            },
            {
                "id": 3,
                "name": "Voice recognition (microphone)",
                "required": False,
                "runner": self.check_microphone_permission,
            },
            {
                "id": 4,
                "name": "Audio output availability",
                "required": False,
                "runner": self.check_audio_output_available,
            },
            {
                "id": 5,
                "name": "Voice-over assets & warm-up",
                "required": False,
                "runner": self._prepare_voice_over,
            },
            {
                "id": 6,
                "name": "System warm-up",
                "required": False,
                "runner": self.warm_up_system,
            },
        ]

        status_map = {req["id"]: "⏳ Pending" for req in requirements}

        def run_and_capture(func):
            buffer = io.StringIO()
            original_stdout = sys.stdout
            sys.stdout = buffer
            success = False
            try:
                result = func()
                success = bool(result) if result is not None else True
            except Exception as exc:
                buffer.write(f"\n❌ Exception: {exc}")
                success = False
            finally:
                sys.stdout = original_stdout
            output = buffer.getvalue().strip()
            return success, output

        # Run all checks silently
        print("\n🔍 Checking prerequisites...")
        has_failure = False
        failed_req = None

        for req in requirements:
            success, output = run_and_capture(req["runner"])

            if success:
                status_map[req["id"]] = "✅ Ready"
            else:
                status_map[req["id"]] = "❌ Failed"
                if req["required"]:
                    has_failure = True
                    failed_req = req
                    break

        # Display the final table with results
        print()
        print("=" * 70)
        print("🔍 PREREQUISITES CHECK")
        print("=" * 70)
        print("┌────┬────────────────────────────────────────────┬──────────────┐")
        print("│ #  │ Requirement                                │ Status       │")
        print("├────┼────────────────────────────────────────────┼──────────────┤")
        for req in requirements:
            status = status_map[req["id"]]
            print(f"│ {req['id']:<2} │ {req['name']:<42} │ {status:<12} │")
        print("└────┴────────────────────────────────────────────┴──────────────┘")

        # Handle failure
        if has_failure:
            print(f"\n❌ {failed_req['name']} failed")
            print("\n❌ Prerequisites not met. Please fix the issue and restart.")
            return False

        print("\n✅ Prerequisites complete - systems ready for instant use")
        return True

    def check_screen_permission(self) -> bool:
        """Check screen recording permission"""
        try:
            result = capture_fullscreen_once(
                width=100, height=100,
                timeout_sec=config.CAPTURE_TIMEOUT_SEC, use_cache=False
            )
            if result:
                self.permission_granted = True
                return True
        except (PermissionError, Exception):
            return False
        return False

    def check_gemini_setup(self) -> bool:
        """Check if Gemini API is configured"""
        api_key = os.getenv("GEMINI_API_KEY", "")
        return bool(api_key and api_key != "your_gemini_api_key_here")

    def check_microphone_permission(self) -> bool:
        """Check microphone permission and setup voice recognition.

        Uses the configured speech engine preference:
        - "auto": Prefer Apple Speech, fall back to Whisper
        - "apple_speech": Force Apple Speech
        - "whisper": Force Whisper
        """
        # Determine engine preference
        engine_pref = getattr(config, 'SPEECH_ENGINE', 'auto')

        # Check availability based on preference
        if engine_pref == "apple_speech" and not APPLE_SPEECH_AVAILABLE:
            return False
        if engine_pref == "whisper" and not PYAUDIO_AVAILABLE:
            return False
        if engine_pref == "auto" and not APPLE_SPEECH_AVAILABLE and not PYAUDIO_AVAILABLE:
            return False

        try:
            # Get Apple Speech settings
            locale = getattr(config, 'APPLE_SPEECH_LOCALE', 'en-US')
            vocabulary = getattr(config, 'APPLE_SPEECH_VOCABULARY', [])
            on_device_only = getattr(config, 'APPLE_SPEECH_ON_DEVICE_ONLY', True)

            # Determine which engine to use
            engine = None if engine_pref == "auto" else engine_pref

            self.voice_recognizer = StreamingRecognizer(
                model_size=config.WHISPER_MODEL_SIZE,
                engine=engine,
                locale=locale,
                vocabulary=vocabulary,
                on_device_only=on_device_only
            )
            return True
        except (FileNotFoundError, RuntimeError, Exception):
            return False

    def check_audio_output_available(self) -> bool:
        """Check if system audio output is available (for voice-over)."""
        try:
            subprocess.run(
                ["osascript", "-e", "output muted of (get volume settings)"],
                capture_output=True,
                text=True,
                timeout=2,
                check=True,
            )
            return True
        except Exception:
            return False

    def warm_up_system(self):
        """Warm up both capture system and Gemini API for zero latency during workflows"""
        if not config.WARM_UP_ON_START:
            return True

        success_count = 0

        # 1. Warm up capture system
        try:
            prewarm_capture_system()
            success_count += 1
        except Exception:
            pass

        # 2. Warm up Gemini API (only if API key is configured)
        api_key = os.getenv("GEMINI_API_KEY", "")
        if api_key and api_key != "your_gemini_api_key_here":
            try:
                prewarm()
                success_count += 1
            except Exception:
                pass

        # Return True if at least one system warmed up successfully
        return success_count > 0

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
            engine.warm_up()
            return True
        except Exception:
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
            model_path.unlink(missing_ok=True)

        model_path.parent.mkdir(parents=True, exist_ok=True)

        # Download model file if needed
        if not model_path.exists():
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
            except Exception:
                temp_path.unlink(missing_ok=True)
                return

            temp_path.replace(model_path)

            if not self._is_valid_piper_model(model_path, expected_md5):
                model_path.unlink(missing_ok=True)
                return

        # Download config file if needed
        if not config_path.exists():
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
            except Exception:
                temp_config.unlink(missing_ok=True)
                return

            temp_config.replace(config_path)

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
        # Stop background capture if running
        if self.background_capture:
            try:
                self.background_capture.stop()
            except Exception:
                pass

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
        # Use defaults from config for automatic mode
        width = config.DEFAULT_CAPTURE_WIDTH
        height = config.DEFAULT_CAPTURE_HEIGHT

        # Capture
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
            # Store timing for reporting
            self.workflow_times['capture'] = capture_time / 1000  # Convert to seconds
            return None, webp_data  # Return path will be set after saving
        else:
            return None, None

    def _capture_voice_silent(self) -> tuple[str, float]:
        """Capture voice command silently for automatic workflow. Returns (transcript, duration)"""
        if not self.voice_recognizer:
            return "", 0.0

        # Reset transcript buffers
        if hasattr(self.voice_recognizer, "transcript_buffer"):
            self.voice_recognizer.transcript_buffer = []
        if hasattr(self.voice_recognizer, "stream") and hasattr(self.voice_recognizer.stream, "full_transcript"):
            self.voice_recognizer.stream.full_transcript = []

        print("🎤 Listening...")

        max_duration = 60
        silence_timeout = config.VAD_SILENCE_DURATION
        last_transcript_time = None
        current_streaming_text = ""  # Track the latest streaming text
        finalized_text = ""  # Track finalized transcript

        def on_transcript(text: str, is_final: bool):
            nonlocal last_transcript_time, current_streaming_text, finalized_text
            if is_final and text and text.strip():
                last_transcript_time = time.time()
                finalized_text = text
            elif not is_final and text and text.startswith("💬"):
                # Update transcript display in real-time and capture the text
                transcript_text = text[2:].strip() if len(text) > 2 else ""
                if transcript_text:
                    last_transcript_time = time.time()
                    current_streaming_text = transcript_text  # Capture streaming text
                    print(f"\r💬 {transcript_text}", end="", flush=True)

        try:
            start_time = time.perf_counter()
            self.voice_recognizer.start_streaming(callback=on_transcript)

            while True:
                elapsed = time.perf_counter() - start_time
                inactivity = (time.time() - last_transcript_time) if last_transcript_time else 0

                if elapsed > max_duration:
                    break

                if last_transcript_time and inactivity >= silence_timeout:
                    break

                time.sleep(0.1)

        except KeyboardInterrupt:
            pass
        finally:
            self.voice_recognizer.stop_streaming()
            print()  # New line after transcription
            duration = time.perf_counter() - start_time

            # Use finalized text if available, otherwise use the latest streaming text
            if finalized_text:
                return finalized_text, duration
            elif current_streaming_text:
                # Use the captured streaming text as fallback
                return current_streaming_text, duration
            else:
                # Last resort: try the recognizer's buffer
                try:
                    full_transcript = self.voice_recognizer.get_full_transcript().strip()
                    return full_transcript, duration
                except Exception:
                    return "", duration

    def _prepare_voice_over(self) -> bool:
        """Ensure voice-over assets exist and warm up for instant playback."""
        try:
            self.ensure_piper_installation()
            return self.warm_up_voice_over()
        except Exception:
            return False

    def mode_automatic(self):
        """Continuous automatic workflow - sequential processing with background capture"""
        print("\n" + "=" * 60)
        print("🚀 CONTINUOUS AUTOMATIC WORKFLOW")
        print("=" * 60)
        print("\n⏹️  Press Ctrl+C to stop\n")

        if not self.voice_recognizer:
            print("❌ Voice recognition unavailable")
            return

        # Initialize background capture loop
        capture_interval = getattr(config, 'BACKGROUND_CAPTURE_INTERVAL_MS', 300)
        self.background_capture = BackgroundCaptureLoop(
            width=config.DEFAULT_CAPTURE_WIDTH,
            height=config.DEFAULT_CAPTURE_HEIGHT,
            interval_ms=capture_interval
        )

        workflow_count = 0

        try:
            while True:
                workflow_count += 1
                print(f"\n{'='*60}")
                print(f"Workflow #{workflow_count}")
                print(f"{'='*60}\n")

                # Start background capture when user starts talking
                self.background_capture.start()

                # Step 1: Voice Recognition (with live transcription)
                # Background capture runs during this time
                voice_transcript, voice_time = self._capture_voice_silent()

                if not voice_transcript:
                    print("⚠️  No voice input detected, listening again...\n")
                    workflow_count -= 1
                    # Keep background capture running for next attempt
                    continue

                print(f"✓ Transcribed: \"{voice_transcript}\"\n")

                # Start timing for remaining steps
                workflow_start = time.perf_counter()

                # Step 2: Get cached screenshot (or capture fresh if stale)
                capture_start = time.perf_counter()

                # Try to get cached screenshot (max 500ms old)
                max_age_ms = getattr(config, 'BACKGROUND_CAPTURE_MAX_AGE_MS', 500)
                webp = self.background_capture.get_latest_if_fresh(max_age_ms=max_age_ms)

                if webp:
                    # Use cached screenshot - saved ~100-300ms!
                    capture_time = time.perf_counter() - capture_start
                    cache_age = self.background_capture.last_capture_age_ms
                else:
                    # Fallback: capture fresh if cached is stale
                    _, webp = self.workflow_capture_parallel(auto_mode=True)
                    capture_time = time.perf_counter() - capture_start
                    cache_age = None

                # Stop background capture until next workflow
                self.background_capture.stop()

                if not webp:
                    print("❌ Screen capture failed\n")
                    continue

                # Step 3: Analyze with AI + Streaming TTS (speak while generating)
                # Save screenshot and cleanup old captures in parallel
                print("🤖 Assistant: ", end="", flush=True)
                response_start = time.perf_counter()
                keep_count = getattr(config, 'CAPTURE_KEEP_COUNT', 10)
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
                    save_task = ex.submit(save_webp_to_file, webp, self.capture_dir)
                    cleanup_task = ex.submit(cleanup_old_captures, self.capture_dir, keep_count)
                    result = self._run_assistant_with_streaming_tts(webp, voice_transcript)
                    save_task.result()
                    cleanup_task.result()
                response_time = time.perf_counter() - response_start

                if not result:
                    print("\n❌ AI analysis failed\n")
                    continue

                total_time = time.perf_counter() - workflow_start + voice_time

                # Display timing table (simplified - AI+TTS are now combined)
                print("\n" + "─" * 60)
                print("⏱️  Workflow Timing")
                print("─" * 60)
                print(f"{'Step':<30} {'Time (s)':<15} {'%':<10}")
                print("─" * 60)
                print(f"{'1. Voice Recognition':<30} {voice_time:<15.2f} {voice_time/total_time*100:<10.1f}")
                capture_label = "2. Screen Capture"
                if cache_age is not None:
                    capture_label += f" (cached {cache_age:.0f}ms)"
                print(f"{capture_label:<30} {capture_time:<15.2f} {capture_time/total_time*100:<10.1f}")
                print(f"{'3. AI + Voice (streaming)':<30} {response_time:<15.2f} {response_time/total_time*100:<10.1f}")
                print("─" * 60)
                print(f"{'TOTAL':<30} {total_time:<15.2f} {'100.0':<10}")
                print("─" * 60)

        except KeyboardInterrupt:
            # Ensure background capture is stopped
            if self.background_capture:
                self.background_capture.stop()
            print(f"\n\n✋ Stopped after {workflow_count} workflows")
            print("👋 Goodbye!")

    def _run_assistant_with_streaming_tts(self, webp_data: bytes, user_text: str) -> Optional[str]:
        """
        Run Gemini analysis with streaming TTS - speak sentences as they arrive.
        This overlaps AI generation with TTS for minimum perceived latency.
        Includes conversation memory for context.
        """
        # Check API key
        if not self.check_gemini_setup():
            return None

        # Get voice-over engine
        engine = self._get_voice_over_engine()

        # Get memory context (doesn't block - just reads current state)
        memory_context = self.memory.get_context()

        # Queue for TTS sentences
        tts_queue = queue.Queue()
        tts_done = threading.Event()

        def tts_worker():
            """Background thread to speak sentences as they arrive."""
            while not tts_done.is_set() or not tts_queue.empty():
                try:
                    sentence = tts_queue.get(timeout=0.1)
                    if engine and sentence:
                        try:
                            engine._synthesize_and_play(sentence)
                        except Exception:
                            pass  # Skip problematic sentences
                    tts_queue.task_done()
                except queue.Empty:
                    continue

        def on_sentence(sentence: str):
            """Callback when a complete sentence is ready - queue it for TTS."""
            if sentence and engine:
                tts_queue.put(sentence)

        try:
            # Start TTS worker thread
            tts_thread = threading.Thread(target=tts_worker, daemon=True)
            tts_thread.start()

            # Use assistant with persona and memory context
            result = analyze_assistant_request(
                image_bytes=webp_data,
                user_text=user_text if user_text else "What do you see on my screen? Describe it briefly.",
                model=config.ASSISTANT_MODEL_ID,
                stream=True,
                on_sentence=on_sentence if engine else None,
                memory_context=memory_context
            )

            # Signal TTS worker to finish
            tts_done.set()

            # Wait for TTS to complete (with timeout)
            tts_thread.join(timeout=30)

            # Add turn to memory (async summarization happens in background)
            if result and user_text:
                self.memory.add_turn(user_text, result)

            return result if result else None

        except Exception:
            tts_done.set()
            return None

    def _run_assistant_analysis_silent(self, webp_data: bytes, user_text: str) -> Optional[str]:
        """
        Run Gemini analysis with assistant persona (silent, clean output).
        Uses analyze_assistant_request for charming female assistant responses.
        """
        # Check API key
        if not self.check_gemini_setup():
            return None

        try:
            # Use assistant with persona - streaming response will print directly
            result = analyze_assistant_request(
                image_bytes=webp_data,
                user_text=user_text if user_text else "What do you see on my screen? Describe it briefly.",
                model=config.ASSISTANT_MODEL_ID,
                stream=True
            )
            return result if result else None

        except Exception:
            return None

    def _speak_gemini_response(self, response_text: str) -> bool:
        """
        Speak Gemini response using voice-over.
        Called after Gemini analysis completes.
        """
        if not response_text or not response_text.strip():
            return False

        # Get voice-over engine
        engine = self._get_voice_over_engine()
        if not engine:
            return False

        try:
            # Split into sentences for natural speaking
            sentences = [s.strip() for s in response_text.split('.') if s.strip()]
            if not sentences:
                return False

            # Speak each sentence
            for sentence in sentences:
                # Add period back for natural reading
                full_sentence = sentence + "." if not sentence.endswith(".") else sentence
                try:
                    engine._synthesize_and_play(full_sentence)
                except Exception:
                    continue

            return True

        except Exception:
            return False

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