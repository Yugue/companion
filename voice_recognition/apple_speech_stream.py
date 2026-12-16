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
import json
import time
import sys
from pathlib import Path
from typing import Optional, Callable, List

# Path to the Swift binary
APPLE_SPEECH_BINARY = Path(__file__).parent.parent / "apple_speech" / ".build" / "release" / "AppleSpeechService"


def is_apple_speech_available() -> bool:
    """Check if Apple Speech service is available and authorized."""
    if not APPLE_SPEECH_BINARY.exists():
        return False

    try:
        result = subprocess.run(
            [str(APPLE_SPEECH_BINARY)],
            input='{"command":"status"}\n',
            capture_output=True,
            text=True,
            timeout=12,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False

    if result.returncode != 0:
        return False

    for line in result.stdout.splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(message, dict) and message.get("type") == "status":
            return bool(message.get("available"))
    return False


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

        self.full_transcript = []
        self._last_partial = ""

        # Build command
        cmd = [str(APPLE_SPEECH_BINARY), "--locale", self.locale]
        if self.vocabulary:
            cmd.extend(["--vocabulary", ",".join(self.vocabulary)])
        if not self.on_device_only:
            cmd.append("--allow-cloud")

        process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.process = process
        self.is_running = True
        startup = threading.Event()
        errors = []
        self._reader_thread = threading.Thread(
            target=self._read_output,
            args=(process, callback, startup, errors),
            daemon=True,
        )

        try:
            self._reader_thread.start()
            if not startup.wait(timeout=12):
                raise RuntimeError("Apple Speech service startup timed out")
            if errors:
                raise RuntimeError(f"Apple Speech service failed to start: {errors[0]}")
            self._send_command(process, "start")
            callback("🎤 Ready! Speak now...", False)
        except BaseException:
            self.stop_streaming()
            raise

    def _read_output(self, process, callback, startup, errors):
        """Read only this process's events and report startup success or failure."""
        try:
            for line in process.stdout:
                if not self.is_running or self.process is not process:
                    break
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(message, dict):
                    continue

                if not startup.is_set():
                    message_type = message.get("type")
                    if message_type == "ready":
                        startup.set()
                    elif message_type == "error":
                        errors.append(message.get("message") or "Unknown error")
                        return
                else:
                    self._handle_message(message, callback)
        except Exception as exc:
            if not startup.is_set():
                errors.append(str(exc))
            elif self.is_running and self.process is process:
                print(f"Apple Speech reader error: {exc}")
        finally:
            if not startup.is_set():
                if not errors:
                    errors.append("service exited before it was ready")
                startup.set()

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

    @staticmethod
    def _send_command(process, command: str):
        """Send a command to the Swift subprocess."""
        process.stdin.write(json.dumps({"command": command}) + "\n")
        process.stdin.flush()

    def stop_streaming(self):
        """Stop the recognizer and release its subprocess resources."""
        process = self.process
        if process is None:
            return

        reader = self._reader_thread
        self.is_running = False
        self.process = None
        self._reader_thread = None

        try:
            try:
                self._send_command(process, "quit")
            except OSError:
                pass
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        finally:
            process.stdin.close()
            if reader and reader.ident is not None and reader is not threading.current_thread():
                reader.join(timeout=1)
            process.stdout.close()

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
