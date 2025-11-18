"""
Real-time Voice Streaming with pywhispercpp
With aggressive audio boosting for low-volume microphones
"""

import threading
import queue
import time
import sys
import io
import os
import contextlib
import inspect
from pathlib import Path
from typing import Optional, Callable
import numpy as np

# Suppress all whisper.cpp output
os.environ['WHISPER_CPP_LOG_LEVEL'] = 'OFF'


@contextlib.contextmanager
def suppress_native_logs():
    """Temporarily redirect stdout/stderr to silence native library noise."""
    try:
        old_stdout = os.dup(1)
        old_stderr = os.dup(2)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        yield
    finally:
        try:
            os.dup2(old_stdout, 1)
            os.dup2(old_stderr, 2)
        finally:
            os.close(devnull)
            os.close(old_stdout)
            os.close(old_stderr)

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))
import config

try:
    import pyaudio
    PYAUDIO_AVAILABLE = True
except ImportError:
    pyaudio = None
    PYAUDIO_AVAILABLE = False

try:
    from pywhispercpp.model import Model
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False
    print("Warning: pywhispercpp not installed. Install with: pip install pywhispercpp")


class RealtimeWhisperStream:
    """Real-time streaming voice recognition using pywhispercpp with audio boost"""

    def __init__(self, model_size: str = "tiny"):
        """Initialize real-time whisper streaming"""
        if not WHISPER_AVAILABLE:
            raise ImportError("pywhispercpp not installed. Install with: pip install pywhispercpp")

        self.model_size = model_size

        # Quality-focused tuning knobs
        self.sample_rate = 16000
        self.channels = 1
        self.format = pyaudio.paInt16 if PYAUDIO_AVAILABLE else None
        self.thread_count = max(4, os.cpu_count() or 4)
        self.chunk_duration = getattr(config, "VOICE_CHUNK_DURATION", 0.8)
        self.chunk_overlap = getattr(config, "VOICE_CHUNK_OVERLAP", 0.3)
        self.chunk_samples = max(1, int(self.sample_rate * self.chunk_duration))
        self.chunk_keep_samples = max(
            1, int(self.sample_rate * max(0.1, min(self.chunk_overlap, self.chunk_duration)))
        )
        self.pre_emphasis = getattr(config, "VOICE_PREEMPHASIS", 0.97)
        self.target_rms = getattr(config, "VOICE_TARGET_RMS", 0.2)
        self.noise_floor = getattr(config, "VOICE_NOISE_FLOOR", 120.0)
        self.noise_estimate = self.noise_floor
        self.vad_threshold = getattr(config, "VAD_ENERGY_THRESHOLD", 300)
        self.transcribe_params = set()
        self.whisper_options = {}
        self.context_sentences = []

        # Initialize whisper model (suppress native stdout/stderr spam)
        print(f"Loading {model_size} model...")
        self.model = self._load_model_silently()
        self.transcribe_params = self._get_transcribe_params()
        self.whisper_options = self._build_whisper_options()

        print(f"✅ Model loaded (Metal acceleration auto-enabled on macOS)")

        # State
        self.is_running = False
        self.audio_stream = None
        self.pyaudio_instance = None
        self.audio_queue = queue.Queue()

        # Transcription tracking
        self.full_transcript = []

    def _get_transcribe_params(self):
        """Discover supported kwargs for Model.transcribe"""
        try:
            signature = inspect.signature(self.model.transcribe)
        except (ValueError, AttributeError):
            return set()

        params = set()
        for name, param in signature.parameters.items():
            if name == 'self':
                continue
            params.add(name)
        return params

    def _load_model_silently(self):
        """Load whisper model while suppressing C-level stdout/stderr noise"""
        try:
            with suppress_native_logs():
                return Model(self.model_size, n_threads=self.thread_count)
        except Exception:
            # If something goes wrong, fall back to noisy load for diagnostics
            return Model(self.model_size, n_threads=self.thread_count)

    def _build_whisper_options(self):
        """Prepare whisper decode parameters tuned for quality"""
        requested = {
            "language": config.VOICE_LANGUAGE,
            "translate": False,
            "temperature": getattr(config, "WHISPER_TEMPERATURE", 0.2),
            "beam_size": getattr(config, "WHISPER_BEAM_SIZE", 5),
            "best_of": getattr(config, "WHISPER_BEST_OF", 5),
            "no_speech_thold": 0.2,
            "compression_ratio_thold": 2.4,
            "logprob_thold": -1.0,
            "condition_on_previous_text": getattr(config, "WHISPER_ENABLE_CONTEXT", True),
        }

        initial_prompt = getattr(config, "WHISPER_INITIAL_PROMPT", "").strip()
        if initial_prompt:
            requested["initial_prompt"] = initial_prompt

        options = {}
        for key, value in requested.items():
            if key in self.transcribe_params:
                options[key] = value

        return options

    def _update_context(self, sentence: str):
        """Keep a short rolling context used as the next initial prompt"""
        if not sentence:
            return

        max_sentences = max(0, getattr(config, "WHISPER_CONTEXT_SENTENCES", 0))
        if max_sentences <= 0:
            self.context_sentences = []
            return

        self.context_sentences.append(sentence.strip())
        if len(self.context_sentences) > max_sentences:
            self.context_sentences = self.context_sentences[-max_sentences:]

    def _build_context_prompt(self) -> str:
        """Create lightweight context prompt from recent sentences"""
        if not self.context_sentences:
            base_prompt = getattr(config, "WHISPER_INITIAL_PROMPT", "").strip()
            return base_prompt

        prompt = " ".join(self.context_sentences).strip()
        base_prompt = getattr(config, "WHISPER_INITIAL_PROMPT", "").strip()
        if base_prompt:
            prompt = f"{base_prompt.strip()} {prompt}".strip()

        return prompt

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """Start real-time streaming"""
        if not PYAUDIO_AVAILABLE:
            raise RuntimeError("PyAudio not installed")

        if self.is_running:
            return

        self.is_running = True
        self.full_transcript = []
        self.context_sentences = []

        # Initialize PyAudio
        self.pyaudio_instance = pyaudio.PyAudio()

        # Find microphone
        mic_index = None
        for i in range(self.pyaudio_instance.get_device_count()):
            info = self.pyaudio_instance.get_device_info_by_index(i)
            if "microphone" in info['name'].lower() and info['maxInputChannels'] > 0:
                mic_index = i
                print(f"📱 Using: {info['name']}")
                break

        # Open stream
        self.audio_stream = self.pyaudio_instance.open(
            format=self.format,
            channels=self.channels,
            rate=self.sample_rate,
            input=True,
            input_device_index=mic_index,
            frames_per_buffer=4096,  # Larger buffer for more audio
            stream_callback=self._audio_callback
        )

        # Start processing thread
        self.process_thread = threading.Thread(
            target=self._process_audio_stream,
            args=(callback,),
            daemon=True
        )
        self.process_thread.start()

        self.audio_stream.start_stream()
        print("🎤 Real-time voice streaming started")

    def _audio_callback(self, in_data, frame_count, time_info, status):
        """Audio callback - puts audio data into queue"""
        if self.is_running:
            self.audio_queue.put(in_data)
        return (in_data, pyaudio.paContinue)

    def _update_noise_profile(self, volume: float, is_speaking: bool):
        """Track background noise when idle to improve gating"""
        if is_speaking:
            return
        self.noise_estimate = 0.9 * self.noise_estimate + 0.1 * max(volume, self.noise_floor)

    def _enhance_audio(self, audio_array: np.ndarray) -> np.ndarray:
        """Apply light denoising, pre-emphasis, and RMS normalization"""
        if not len(audio_array):
            return np.array([], dtype=np.float32)

        # Convert to normalized float (-1..1)
        audio = audio_array.astype(np.float32) / 32768.0
        audio -= np.mean(audio)

        # Noise gate using normalized threshold
        threshold = max(self.noise_floor, self.noise_estimate * 0.6) / 32768.0
        if threshold > 0:
            low_mask = np.abs(audio) < threshold
            audio[low_mask] = 0.0

        if self.pre_emphasis:
            audio = np.append(audio[0], audio[1:] - self.pre_emphasis * audio[:-1])

        rms = np.sqrt(np.mean(audio ** 2)) + 1e-6
        target_rms = np.clip(self.target_rms, 0.05, 0.5)
        audio *= (target_rms / rms)

        return np.clip(audio, -1.0, 1.0).astype(np.float32)

    def _transcribe_audio(self, audio_buffer: np.ndarray, context_prompt: str = ""):
        """Run whisper decode with stdout suppressed"""
        if not len(audio_buffer):
            return [], False

        audio_float = np.asarray(audio_buffer, dtype=np.float32)
        options = dict(self.whisper_options)

        if context_prompt and 'initial_prompt' in self.transcribe_params:
            options['initial_prompt'] = context_prompt

        try:
            with suppress_native_logs():
                segments = self.model.transcribe(audio_float, **options)
        except Exception:
            return [], False

        texts = []
        for segment in segments:
            text = segment.text.strip()
            if text and not text.startswith('['):
                texts.append(text)

        return texts, bool(texts)

    def _process_audio_stream(self, callback: Callable[[str, bool], None]):
        """Process audio stream with intelligent detection"""
        accumulated_audio = []
        sentence_audio_buffer = []
        silence_count = 0
        is_speaking = False
        full_sentence = ""
        last_segment = ""
        process_counter = 0
        no_change_count = 0  # Count iterations with no change

        # Determine silence thresholds based on configured chunk window
        chunk_step = max(self.chunk_duration, 0.25)
        silence_limit = max(1, int(max(config.VAD_SILENCE_DURATION, chunk_step) / chunk_step))

        # Initial ready message
        callback("🎤 Ready! Speak now...", False)

        while self.is_running:
            try:
                # Collect multiple chunks
                temp_chunks = []
                deadline = time.time() + self.chunk_duration

                while time.time() < deadline:
                    try:
                        chunk = self.audio_queue.get(timeout=0.05)
                        temp_chunks.append(chunk)
                    except queue.Empty:
                        continue

                if temp_chunks:
                    # Combine all chunks
                    combined_audio = b''.join(temp_chunks)
                    audio_array = np.frombuffer(combined_audio, dtype=np.int16)

                    # Calculate volume
                    volume = np.abs(audio_array).mean()
                    max_volume = np.abs(audio_array).max()

                    # Learn background noise profile when idle
                    self._update_noise_profile(volume, is_speaking)

                    # Enhance audio before feeding whisper
                    enhanced_audio = self._enhance_audio(audio_array)

                    # Adaptive VAD threshold (baseline or 20% above noise)
                    dynamic_threshold = max(self.vad_threshold, self.noise_estimate * 1.2)

                    # Voice activity detection using adaptive threshold
                    if volume > dynamic_threshold or max_volume > dynamic_threshold * 1.5:
                        if not is_speaking:
                            is_speaking = True
                            callback("🔴 Listening...", False)
                            accumulated_audio = []
                            sentence_audio_buffer = []
                            # Debug: show volume
                            # print(f"\n[DEBUG] Voice detected! Volume: {volume:.1f}, Boosted: {boosted_volume:.1f}, Max: {max_volume}")

                        silence_count = 0
                        accumulated_audio.append(enhanced_audio)
                        sentence_audio_buffer.append(enhanced_audio)

                        # Process once we have enough context for quality decode
                        total_samples = sum(len(a) for a in accumulated_audio)

                        if total_samples >= self.chunk_samples:
                            full_audio = np.concatenate(accumulated_audio)
                            sentence_audio = np.concatenate(sentence_audio_buffer) if sentence_audio_buffer else full_audio

                            keep_samples = self.chunk_keep_samples
                            if len(full_audio) > keep_samples:
                                accumulated_audio = [full_audio[-keep_samples:]]
                            else:
                                accumulated_audio = accumulated_audio[-1:]

                            context_prompt = self._build_context_prompt()
                            texts, success = self._transcribe_audio(sentence_audio, context_prompt)

                            if success and texts:
                                new_segment = ' '.join(texts)

                                if new_segment:
                                    if new_segment != last_segment:
                                        full_sentence = new_segment
                                        last_segment = new_segment
                                        no_change_count = 0

                                        # Display accumulated sentence
                                        callback(f"💬 {full_sentence}", False)

                                        if any(full_sentence.rstrip().endswith(p) for p in ['.', '!', '?']):
                                            silence_count = silence_limit
                                    else:
                                        no_change_count += 1
                            else:
                                no_change_count += 1

                    else:
                        # Silence detected
                        if is_speaking:
                            silence_count += 1

                            # Smart ending detection
                            should_finalize = False

                            # Quick finalization if punctuation detected
                            if full_sentence and any(full_sentence.rstrip().endswith(p) for p in ['.', '!', '?']):
                                should_finalize = True
                            # Or if no changes for a while (finished speaking)
                            elif no_change_count >= silence_limit and full_sentence:
                                should_finalize = True
                            # Or standard silence threshold
                            elif silence_count >= silence_limit and full_sentence:
                                should_finalize = True

                            if should_finalize:
                                if full_sentence:
                                    final_sentence = full_sentence
                                    if sentence_audio_buffer:
                                        final_audio = np.concatenate(sentence_audio_buffer)
                                        context_prompt = self._build_context_prompt()
                                        texts, success = self._transcribe_audio(final_audio, context_prompt)
                                        if success and texts:
                                            refined = ' '.join(texts).strip()
                                            if refined:
                                                final_sentence = refined

                                    self.full_transcript.append(final_sentence)
                                    self._update_context(final_sentence)
                                    callback(final_sentence, True)

                                is_speaking = False
                                accumulated_audio = []
                                sentence_audio_buffer = []
                                full_sentence = ""
                                last_segment = ""
                                silence_count = 0
                                no_change_count = 0

                # Show periodic status
                process_counter += 1
                if process_counter % 6 == 0 and not is_speaking:  # Every 3 seconds
                    callback("💭 Waiting for speech...", False)

                time.sleep(0.05)

            except Exception as e:
                print(f"Error in processing: {e}")
                time.sleep(0.1)

    def stop_streaming(self):
        """Stop streaming"""
        self.is_running = False

        if self.audio_stream:
            self.audio_stream.stop_stream()
            self.audio_stream.close()

        if self.pyaudio_instance:
            self.pyaudio_instance.terminate()

        print("✅ Streaming stopped")

    def shutdown(self):
        """Release native resources quietly."""
        with suppress_native_logs():
            model = getattr(self, "model", None)
            self.model = None
            if model is not None:
                del model

    def get_full_transcript(self) -> str:
        """Get complete transcript"""
        return ' '.join(self.full_transcript)


class RealTimeRecognizer:
    """Simple real-time recognizer"""

    def __init__(self, model_size: str = "tiny"):
        """Initialize real-time recognizer"""
        self.stream = RealtimeWhisperStream(model_size=model_size)
        self.transcript_buffer = []

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """Start streaming"""
        self.transcript_buffer = []

        def stream_callback(text: str, is_final: bool):
            """Handle streaming updates"""
            if is_final:
                self.transcript_buffer.append(text)
                callback(text, True)
            else:
                callback(text, False)

        self.stream.start_streaming(callback=stream_callback)

    def stop_streaming(self):
        """Stop streaming"""
        self.stream.stop_streaming()

    def get_full_transcript(self) -> str:
        """Get complete transcript"""
        return ' '.join(self.transcript_buffer)

    def get_sentences(self):
        """Get list of finalized sentence segments"""
        return list(self.transcript_buffer)

    def shutdown(self):
        """Release underlying resources."""
        self.stream.shutdown()