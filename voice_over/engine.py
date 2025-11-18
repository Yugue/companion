"""
Minimal wrapper around a Swift-based AVSpeechSynthesizer helper.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional


class VoiceOverEngine:
    """Dispatches text-to-speech via a Swift helper that uses AVSpeechSynthesizer."""

    def __init__(
        self,
        voice: str,
        swift_helper: Optional[Path] = None,
        swift_binary: Optional[str] = None,
        warmup_timeout: float = 5.0,
    ):
        self.voice = voice
        self.swift_helper = swift_helper or Path(__file__).with_name("say.swift")
        self.swift_binary = swift_binary or shutil.which("swift") or "/usr/bin/swift"
        self.warmup_timeout = warmup_timeout

        if not Path(self.swift_binary).exists():
            raise RuntimeError(
                "Swift compiler not found. Install Xcode Command Line Tools (xcode-select --install)."
            )

        if not self.swift_helper.exists():
            raise RuntimeError(f"Swift helper missing: {self.swift_helper}")

    def speak(self, text: str):
        """Convert text to speech with minimal latency."""
        if not text or not text.strip():
            return
        self._run_helper(text.strip(), warmup=False)

    def warm_up(self):
        """Preload AVSpeechSynthesizer to avoid first-run lag."""
        self._run_helper("Warm up", warmup=True, timeout=self.warmup_timeout)

    def _run_helper(self, text: str, warmup: bool, timeout: Optional[float] = None):
        cmd = [
            self.swift_binary,
            str(self.swift_helper),
            "--voice",
            self.voice,
            "--text",
            text,
        ]

        if warmup:
            cmd.append("--warmup")

        try:
            subprocess.run(cmd, check=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            if warmup:
                raise RuntimeError("Voice-over warm-up timed out") from exc
            raise
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f"Voice-over helper failed: {exc}") from exc

