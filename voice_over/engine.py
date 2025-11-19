"""
Voice-over engine backed by Piper (https://github.com/rhasspy/piper).
Produces high-quality neural speech locally with minimal latency.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable, Optional


class VoiceOverEngine:
    """Stream text to Piper and play audio locally."""

    def __init__(
        self,
        piper_binary: str,
        model_path: str,
        player_binary: str,
        sample_rate: int = 22050,  # Note: Not used by piper, kept for compatibility
        noise_scale: float = 1.0,  # Cheerfulness/expressiveness
        length_scale: float = 0.75,  # Cadence/speech speed
        noise_w_scale: float = 1.0,  # Articulation/phoneme width noise
        sentence_silence: float = 0.0,  # Audio silence after sentences
        volume: float = 1.0,  # Volume multiplier
        normalize: bool = True,  # Audio normalization
        speaker: Optional[str] = None,
    ):
        self.piper_binary = shutil.which(piper_binary) or piper_binary
        self.model_path = Path(model_path)
        self.player_binary = shutil.which(player_binary) or player_binary
        self.sample_rate = sample_rate  # Kept for backward compatibility, not used in command
        self.noise_scale = noise_scale  # Cheerfulness
        self.length_scale = length_scale  # Cadence/speed
        self.noise_w_scale = noise_w_scale  # Articulation
        self.sentence_silence = sentence_silence  # Audio pause
        self.volume = volume  # Volume
        self.normalize = normalize  # Normalization
        self.speaker = speaker

        if not Path(self.piper_binary).exists():
            raise RuntimeError(
                f"Piper executable not found: {self.piper_binary}. "
                "Install piper-tts and ensure the binary is on PATH."
            )

        if not self.model_path.exists():
            raise RuntimeError(
                f"Piper model not found at {self.model_path}. "
                "Download the Amy high-quality model and update VOICE_OVER_PIPER_MODEL."
            )

        if not Path(self.player_binary).exists():
            raise RuntimeError(
                f"Audio player not found: {self.player_binary}. "
                "Set VOICE_OVER_AUDIO_PLAYER to a valid command (e.g. /usr/bin/afplay)."
            )

    def warm_up(self):
        """Generate a tiny clip to ensure the model is resident in memory."""
        self._synthesize(text="Warm up", play=False, length_scale_override=1.2)

    def speak_stream(self, chunks: Iterable[str]):
        """Speak incremental chunks sequentially with minimal overhead."""
        for chunk in chunks:
            text = (chunk or "").strip()
            if not text:
                continue
            self._synthesize_and_play(text)

    # Internal helpers -----------------------------------------------------

    def _build_base_command(
        self,
        *,
        noise_scale: Optional[float] = None,
        length_scale: Optional[float] = None,
        noise_w_scale: Optional[float] = None,
        sentence_silence: Optional[float] = None,
        volume: Optional[float] = None,
    ) -> list[str]:
        args = [self.piper_binary, "--model", str(self.model_path)]
        if self.speaker:
            args.extend(["--speaker", self.speaker])
        args.extend(
            [
                "--noise_scale",
                str(noise_scale if noise_scale is not None else self.noise_scale),
                "--length_scale",
                str(length_scale if length_scale is not None else self.length_scale),
            ]
        )

        # Add optional advanced parameters
        if noise_w_scale is not None or self.noise_w_scale != 1.0:
            args.extend([
                "--noise_w_scale",
                str(noise_w_scale if noise_w_scale is not None else self.noise_w_scale),
            ])

        if sentence_silence is not None or self.sentence_silence > 0:
            args.extend([
                "--sentence_silence",
                str(sentence_silence if sentence_silence is not None else self.sentence_silence),
            ])

        if volume is not None or self.volume != 1.0:
            args.extend([
                "--volume",
                str(volume if volume is not None else self.volume),
            ])

        if not self.normalize:
            args.append("--no_normalize")

        return args

    def _synthesize_and_play(self, text: str):
        self._synthesize(text=text, play=True)

    def _synthesize(
        self,
        text: str,
        play: bool,
        length_scale_override: Optional[float] = None,
        noise_scale_override: Optional[float] = None,
    ):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_wave:
            tmp_path = Path(tmp_wave.name)

        try:
            cmd = self._build_base_command(
                noise_scale=noise_scale_override,
                length_scale=length_scale_override,
            ) + ["--output_file", str(tmp_path)]
            # Piper now expects text via stdin instead of --text parameter
            subprocess.run(cmd, check=True, input=text.encode('utf-8'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            if play:
                subprocess.run(
                    [self.player_binary, str(tmp_path)],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        finally:
            tmp_path.unlink(missing_ok=True)

