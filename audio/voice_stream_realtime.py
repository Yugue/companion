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
from pathlib import Path
from typing import Optional, Callable
import numpy as np

# Suppress all whisper.cpp output
os.environ['WHISPER_CPP_LOG_LEVEL'] = 'OFF'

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

        # Initialize whisper model (suppress all output)
        print(f"Loading {model_size} model...")

        # Suppress model loading output
        with contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            self.model = Model(model_size, n_threads=4)

        print(f"✅ Model loaded (Metal acceleration auto-enabled on macOS)")

        # Audio parameters
        self.sample_rate = 16000
        self.channels = 1
        self.format = pyaudio.paInt16 if PYAUDIO_AVAILABLE else None

        # State
        self.is_running = False
        self.audio_stream = None
        self.pyaudio_instance = None
        self.audio_queue = queue.Queue()

        # Transcription tracking
        self.full_transcript = []

    def start_streaming(self, callback: Callable[[str, bool], None]):
        """Start real-time streaming"""
        if not PYAUDIO_AVAILABLE:
            raise RuntimeError("PyAudio not installed")

        if self.is_running:
            return

        self.is_running = True
        self.full_transcript = []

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

    def _process_audio_stream(self, callback: Callable[[str, bool], None]):
        """Process audio stream with intelligent detection"""
        accumulated_audio = []
        silence_count = 0
        is_speaking = False
        full_sentence = ""  # Accumulate full sentence
        last_segment = ""   # Track last segment to detect changes
        process_counter = 0
        no_change_count = 0  # Count iterations with no change

        # Determine silence thresholds based on config setting (0.5s steps)
        silence_limit = max(1, int(max(config.VAD_SILENCE_DURATION, 0.5) / 0.5))

        # Initial ready message
        callback("🎤 Ready! Speak now...", False)

        while self.is_running:
            try:
                # Collect multiple chunks
                temp_chunks = []
                deadline = time.time() + 0.5  # Collect for 500ms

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

                    # Aggressive boost for low-volume mics
                    if volume < 100:
                        boost_factor = min(20.0, 1000.0 / max(volume, 1))
                        audio_array = np.clip(audio_array * boost_factor, -32768, 32767).astype(np.int16)
                        boosted_volume = np.abs(audio_array).mean()
                    else:
                        boosted_volume = volume

                    # Voice activity detection with very low threshold
                    if boosted_volume > 50 or max_volume > 100:
                        if not is_speaking:
                            is_speaking = True
                            callback("🔴 Listening...", False)
                            accumulated_audio = []
                            # Debug: show volume
                            # print(f"\n[DEBUG] Voice detected! Volume: {volume:.1f}, Boosted: {boosted_volume:.1f}, Max: {max_volume}")

                        silence_count = 0
                        accumulated_audio.append(audio_array)

                        # Process every 0.5 seconds for faster response
                        total_samples = sum(len(a) for a in accumulated_audio)
                        # Debug: show accumulation
                        # print(f"\n[DEBUG] Accumulated samples: {total_samples}, Need: {self.sample_rate * 0.5}")

                        if total_samples >= self.sample_rate * 0.5:  # 0.5 seconds
                            # Combine all accumulated audio
                            full_audio = np.concatenate(accumulated_audio)
                            # print(f"[DEBUG] Processing {len(full_audio)} samples")

                            # Keep last 0.5 seconds for continuity
                            keep_samples = int(self.sample_rate * 0.5)
                            accumulated_audio = [full_audio[-keep_samples:]] if len(full_audio) > keep_samples else accumulated_audio[-1:]

                            # Convert to float for whisper
                            audio_float = full_audio.astype(np.float32) / 32768.0

                            # Transcribe (suppress progress output)
                            try:
                                # Save current file descriptors
                                old_stdout = os.dup(1)
                                old_stderr = os.dup(2)

                                # Open devnull
                                devnull = os.open(os.devnull, os.O_WRONLY)

                                # Redirect stdout and stderr to devnull
                                os.dup2(devnull, 1)
                                os.dup2(devnull, 2)

                                try:
                                    segments = self.model.transcribe(audio_float, language='en')
                                finally:
                                    # Restore original stdout and stderr
                                    os.dup2(old_stdout, 1)
                                    os.dup2(old_stderr, 2)
                                    os.close(devnull)
                                    os.close(old_stdout)
                                    os.close(old_stderr)

                                # Extract text
                                texts = []
                                for segment in segments:
                                    text = segment.text.strip()
                                    if text and not text.startswith('['):
                                        texts.append(text)

                                if texts:
                                    new_segment = ' '.join(texts)

                                    # Simple approach: if we have new text, update
                                    if new_segment:
                                        # Check if this is completely new or an extension
                                        if new_segment != last_segment:
                                            # Update the full sentence
                                            if not full_sentence:
                                                # First segment
                                                full_sentence = new_segment
                                            elif new_segment.startswith(full_sentence):
                                                # New segment contains the old one, just replace
                                                full_sentence = new_segment
                                            elif full_sentence in new_segment:
                                                # Similar case
                                                full_sentence = new_segment
                                            else:
                                                # Might be continuation or new sentence
                                                # Simple heuristic: if very different, replace
                                                full_sentence = new_segment

                                            last_segment = new_segment
                                            no_change_count = 0

                                            # Display accumulated sentence
                                            callback(f"💬 {full_sentence}", False)

                                            # Check for sentence ending punctuation
                                            if any(full_sentence.rstrip().endswith(p) for p in ['.', '!', '?']):
                                                # Natural sentence ending detected
                                                silence_count = silence_limit  # Force finalization
                                        else:
                                            no_change_count += 1

                            except Exception as e:
                                # Silently continue
                                pass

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
                                # Finalize
                                if full_sentence:
                                    self.full_transcript.append(full_sentence)
                                    callback(full_sentence, True)

                                is_speaking = False
                                accumulated_audio = []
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