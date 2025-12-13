"""
Apple Speech Recognition Stream - Python wrapper for AppleSpeechService

Uses Apple's SFSpeechRecognizer via a Swift CLI subprocess for:
- On-device speech recognition (no cloud calls)
- Streaming partial and final results
- Built-in noise reduction
- Custom vocabulary support

This is a drop-in replacement for the Whisper-based recognizer.
"""

import subprocess
import threading
import queue
import json
import time
import os
import sys
from pathlib import Path
from typing import Optional, Callable, List

# Path to the Swift binary
APPLE_SPEECH_BINARY = Path(__file__).parent.parent / "apple_speech" / ".build" / "release" / "AppleSpeechService"


def is_apple_speech_available() -> bool:
    """Check if Apple Speech service is available and authorized."""
    if not APPLE_SPEECH_BINARY.exists():
        return False

    proc = None
    try:
        # Quick status check
        proc = subprocess.Popen(
            [str(APPLE_SPEECH_BINARY)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )

        # Wait for ready
        ready = False
        for _ in range(50):  # 5 second timeout
            line = proc.stdout.readline()
            if not line:
                break
            try:
                msg = json.loads(line.strip())
                if msg.get("type") == "ready":
                    ready = True
                    break
                elif msg.get("type") == "error":
                    return False
            except json.JSONDecodeError:
                continue
            time.sleep(0.1)

        if ready:
            # Send status command
            proc.stdin.write('{"command":"status"}\n')
            proc.stdin.flush()

            # Read status
            for _ in range(10):
                line = proc.stdout.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line.strip())
                    if msg.get("type") == "status":
                        proc.stdin.write('{"command":"quit"}\n')
                        proc.stdin.flush()
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                        return msg.get("available", False)
                except json.JSONDecodeError:
                    continue
                time.sleep(0.1)

        return False

    except Exception:
        return False
    finally:
        if proc:
            try:
                # Close pipes to avoid ResourceWarning
                if proc.stdin:
                    proc.stdin.close()
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()
                proc.terminate()
                proc.wait(timeout=1)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class AppleSpeechStream:
    """Real-time streaming speech recognition using Apple's Speech framework"""

    def __init__(self, locale: str = "en-US", vocabulary: Optional[List[str]] = None,
                 on_device_only: bool = True):
        """
        Initialize Apple Speech streaming.

        Args:
            locale: Language locale (e.g., "en-US", "en-GB")
            vocabulary: Optional list of custom vocabulary words for better recognition
            on_device_only: If True, force on-device recognition. If False, allow cloud fallback.
        """
        self.locale = locale
        self.vocabulary = vocabulary or []
        self.on_device_only = on_device_only
        self.process: Optional[subprocess.Popen] = None
        self.is_running = False
        self.full_transcript: List[str] = []
        self._reader_thread: Optional[threading.Thread] = None
        self._output_queue: queue.Queue = queue.Queue()
        self._last_partial = ""

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """
        Start streaming speech recognition.

        Args:
            callback: Function(text, is_final) called with transcription updates
                     text: The transcribed text
                     is_final: True when utterance is complete
        """
        if self.is_running:
            return

        if not APPLE_SPEECH_BINARY.exists():
            raise FileNotFoundError(f"Apple Speech binary not found at {APPLE_SPEECH_BINARY}")

        self.is_running = True
        self.full_transcript = []
        self._last_partial = ""

        # Build command
        cmd = [str(APPLE_SPEECH_BINARY), "--locale", self.locale]
        if self.vocabulary:
            cmd.extend(["--vocabulary", ",".join(self.vocabulary)])
        if not self.on_device_only:
            cmd.append("--allow-cloud")

        # Start subprocess
        self.process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )

        # Start reader thread
        self._reader_thread = threading.Thread(
            target=self._read_output,
            args=(callback,),
            daemon=True
        )
        self._reader_thread.start()

        # Wait for ready
        ready_event = threading.Event()
        start_time = time.time()

        def wait_for_ready():
            while time.time() - start_time < 10:  # 10 second timeout
                try:
                    msg = self._output_queue.get(timeout=0.1)
                    if msg.get("type") == "ready":
                        ready_event.set()
                        return
                    elif msg.get("type") == "error":
                        print(f"Apple Speech error: {msg.get('message')}")
                        return
                except queue.Empty:
                    continue

        wait_thread = threading.Thread(target=wait_for_ready, daemon=True)
        wait_thread.start()
        wait_thread.join(timeout=10)

        if not ready_event.is_set():
            self.stop_streaming()
            raise RuntimeError("Apple Speech service failed to start")

        # Send start command
        self._send_command("start")
        callback("🎤 Ready! Speak now...", False)

    def _read_output(self, callback: Callable[[str, bool], None]):
        """Background thread to read subprocess output."""
        try:
            while self.is_running and self.process:
                line = self.process.stdout.readline()
                if not line:
                    break

                try:
                    msg = json.loads(line.strip())
                    self._output_queue.put(msg)
                    self._handle_message(msg, callback)
                except json.JSONDecodeError:
                    continue

        except Exception as e:
            if self.is_running:
                print(f"Apple Speech reader error: {e}")

    def _handle_message(self, msg: dict, callback: Callable[[str, bool], None]):
        """Process a message from the Swift service."""
        msg_type = msg.get("type", "")

        if msg_type == "partial":
            text = msg.get("text", "")
            if text and text != self._last_partial:
                self._last_partial = text
                callback(f"💬 {text}", False)

        elif msg_type == "final":
            text = msg.get("text", "")
            if text:
                self.full_transcript.append(text)
                self._last_partial = ""
                callback(text, True)

        elif msg_type == "listening":
            callback("🔴 Listening...", False)

        elif msg_type == "error":
            error_msg = msg.get("message", "Unknown error")
            # Don't callback for routine errors
            if "timeout" not in error_msg.lower():
                print(f"Apple Speech: {error_msg}")

    def _send_command(self, command: str, **kwargs):
        """Send a command to the Swift subprocess."""
        if not self.process or not self.process.stdin:
            return

        msg = {"command": command, **kwargs}
        try:
            self.process.stdin.write(json.dumps(msg) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError):
            pass

    def stop_streaming(self):
        """Stop streaming recognition."""
        if not self.is_running:
            return

        self.is_running = False

        if self.process:
            try:
                self._send_command("quit")
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            except Exception:
                pass
            finally:
                self.process = None

        print("✅ Apple Speech stopped")

    def get_full_transcript(self) -> str:
        """Get complete transcript of all recognized utterances."""
        return " ".join(self.full_transcript)

    def shutdown(self):
        """Release all resources."""
        self.stop_streaming()


class AppleSpeechRecognizer:
    """
    High-level recognizer using Apple Speech.
    Drop-in replacement for RealTimeRecognizer.
    """

    def __init__(self, locale: str = "en-US", vocabulary: Optional[List[str]] = None,
                 on_device_only: bool = True):
        """
        Initialize the Apple Speech recognizer.

        Args:
            locale: Language locale (e.g., "en-US")
            vocabulary: Custom vocabulary words
            on_device_only: If True, force on-device recognition (faster, private).
                           If False, allow cloud fallback (may be more accurate).
        """
        self.stream = AppleSpeechStream(locale=locale, vocabulary=vocabulary,
                                         on_device_only=on_device_only)
        self.transcript_buffer: List[str] = []
        mode = "on-device" if on_device_only else "cloud-enabled"
        print(f"🍎 Apple Speech recognizer ready (locale: {locale}, {mode})")

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """Start streaming recognition."""
        self.transcript_buffer = []

        def stream_callback(text: str, is_final: bool):
            if is_final:
                self.transcript_buffer.append(text)
            callback(text, is_final)

        self.stream.start_streaming(callback=stream_callback)

    def stop_streaming(self):
        """Stop streaming recognition."""
        self.stream.stop_streaming()

    def get_full_transcript(self) -> str:
        """Get complete transcript."""
        return " ".join(self.transcript_buffer)

    def get_sentences(self) -> List[str]:
        """Get list of finalized sentences."""
        return list(self.transcript_buffer)

    def shutdown(self):
        """Release resources."""
        self.stream.shutdown()


# For testing
if __name__ == "__main__":
    print("Testing Apple Speech recognition...")

    if not is_apple_speech_available():
        print("Apple Speech not available!")
        sys.exit(1)

    print("Apple Speech is available!")

    # Quick test
    recognizer = AppleSpeechRecognizer()

    results = []
    def on_result(text, is_final):
        print(f"{'[FINAL]' if is_final else '[PARTIAL]'}: {text}")
        if is_final:
            results.append(text)

    try:
        recognizer.start_streaming(on_result)
        print("\nSpeak now... (Ctrl+C to stop)\n")

        # Run for 10 seconds or until Ctrl+C
        time.sleep(10)

    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        recognizer.stop_streaming()
        print(f"\nFull transcript: {recognizer.get_full_transcript()}")
