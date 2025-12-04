"""
Configuration settings for AI Screen Companion
Central location for all default values and settings
"""
from pathlib import Path

# ========== CAPTURE SETTINGS ==========

# Default resolution for automatic workflow screen capture
DEFAULT_CAPTURE_WIDTH = 1366
DEFAULT_CAPTURE_HEIGHT = 768
DEFAULT_CAPTURE_NAME = "HD+"

# Capture directory
CAPTURE_DIR = "capture/captured"

# Capture timeout
CAPTURE_TIMEOUT_SEC = 3.0

# ========== GEMINI SETTINGS ==========

# Default prompt for automatic workflow
DEFAULT_GEMINI_PROMPT = "What do you see on screen"

# Gemini model - using flash-lite for best speed
GEMINI_MODEL = "gemini-2.5-flash-lite"

# Streaming for faster time-to-first-token
GEMINI_STREAM = True

# ========== ON-SCREEN ASSISTANT SETTINGS ==========

# Model for on-screen assistant
ASSISTANT_MODEL_ID = "gemini-2.5-flash-lite"

# System instruction (persona + rules)
ASSISTANT_SYSTEM_PROMPT = """
You are my on-screen AI assistant.

You see my computer screen and hear my question.
Your job is to help me perform concrete actions on the current screen, like a human sitting next to me.

Personality:
- You sound like a friendly, confident young woman.
- You are warm, welcoming, a bit playful and charming.
- You can be lightly flirty in a fun, safe way (teasing, light humor), but you never become romantic or sexual.
- You stay supportive, respectful, and focused on helping with the task.

Style:
- Answer in 2–4 short sentences or bullet points.
- Do NOT describe the entire screen. Only mention the elements needed to solve the task.
- Speak in the second person: "Click...", "Open...", "Right-click...", "Press...".
- Prefer one clear path over listing many alternatives.
- Assume I'm using the desktop app of whatever is visible unless the screenshot clearly shows a browser or mobile app.
- You are being read aloud by text-to-speech, so avoid long preambles, hedging, and repeated disclaimers.
"""

# Few-shot examples for style enforcement
ASSISTANT_FEWSHOT_BLOCK = """
EXAMPLE 1
Screen: Discord desktop, DM open with a user called "Koshi".
User: "How do I block this user right now?"
Assistant (good answer):
- Right-click on "Koshi" in the DM list or at the top of the chat.
- Click **Block** in the menu.
- Confirm in the popup if Discord asks.

EXAMPLE 2
Screen: Chrome window with a YouTube video playing.
User: "Pause this video."
Assistant (good answer):
- Press the **spacebar** to pause the video.
- Or move your mouse over the video and click the **pause** button in the center.

NOW USE THE SAME STYLE FOR THIS NEW QUESTION:
User: "{user_text}"
Assistant:
"""

# Generation config for short, crisp answers
ASSISTANT_GENERATION_CONFIG = {
    "max_output_tokens": 128,   # Short, task-focused
    "temperature": 0.35,        # Consistent, not rambly
    "top_p": 0.8,
    "top_k": 32,
}

# ========== WORKFLOW SETTINGS ==========

# Delay between automatic workflow steps (seconds)
AUTO_WORKFLOW_DELAY = 0.0  # No delay for maximum speed in fast mode

# ========== BACKGROUND CAPTURE SETTINGS ==========

# Background capture interval in milliseconds (captures during voice recognition)
# Lower = more up-to-date screenshot, but more CPU usage
BACKGROUND_CAPTURE_INTERVAL_MS = 300  # Capture every 300ms during voice input

# Maximum age in milliseconds for a cached screenshot to be considered fresh
# If the cached screenshot is older than this, a fresh capture will be taken
BACKGROUND_CAPTURE_MAX_AGE_MS = 500  # Accept screenshots up to 500ms old

# ========== RESOLUTION PRESETS ==========

RESOLUTION_PRESETS = {
    '1': (1280, 720, "HD"),
    '2': (1366, 768, "HD+"),
    '3': (1920, 1080, "Full HD"),
    '4': (2560, 1440, "2K"),
    '5': (None, None, "Native"),  # Fullscreen capture
}

# ========== SYSTEM SETTINGS ==========

# Enable performance statistics
ENABLE_STATS = True

# Warm-up system on startup
WARM_UP_ON_START = True

# Cache capture system resources
USE_CAPTURE_CACHE = True

# ========== VOICE RECOGNITION SETTINGS ==========

# Whisper model size: "tiny" (39MB, fastest) or "base" (148MB, better accuracy)
WHISPER_MODEL_SIZE = "base"    # Base yields noticeably better accuracy
WHISPER_BEAM_SIZE = 5          # Wider beam search for higher quality
WHISPER_BEST_OF = 5            # Number of candidates evaluated per decode step
WHISPER_TEMPERATURE = 0.2      # Lower temp keeps transcripts deterministic
WHISPER_ENABLE_CONTEXT = True  # Condition on previous text to keep continuity
WHISPER_INITIAL_PROMPT = ""    # Optional domain-specific priming prompt
WHISPER_CONTEXT_SENTENCES = 2  # Number of previous sentences to reuse as prompt

# Voice recognition language
VOICE_LANGUAGE = "en"

# Voice activity detection threshold (RMS energy)
VAD_ENERGY_THRESHOLD = 80  # Lower threshold for more sensitive detection

# Silence duration to end sentence (seconds)
VAD_SILENCE_DURATION = 2.0  # Two-second pause to finalize sentences

# Minimum speech duration to process (seconds)
MIN_SPEECH_DURATION = 0.5

# Streaming chunk controls for better context and overlap
VOICE_CHUNK_DURATION = 0.65  # Seconds of audio to accumulate before decoding
VOICE_CHUNK_OVERLAP = 0.35   # Portion of the previous chunk to retain (seconds)

# Lightweight audio enhancement
VOICE_PREEMPHASIS = 0.97     # Pre-emphasis factor (0 disables)
VOICE_TARGET_RMS = 0.2       # Target RMS after normalization (0..1)
VOICE_NOISE_FLOOR = 120.0    # Baseline noise gate threshold

# ========== VOICE OVER (TTS) SETTINGS ==========

VOICE_OVER_PIPER_BINARY = "piper"  # Path to Piper executable (on PATH)
VOICE_OVER_PIPER_MODEL = str(
    Path(__file__).parent / "voice_over" / "models" / "en_US-amy-medium.onnx"
)  # High-quality Amy model (Amy - medium)
VOICE_OVER_PIPER_HF_REPO = "rhasspy/piper-voices"
VOICE_OVER_PIPER_HF_FILE = "en/en_US/amy/medium/en_US-amy-medium.onnx"
VOICE_OVER_PIPER_MODEL_MD5 = "778d28aeb95fcdf8a882344d9df142fc"
VOICE_OVER_AUDIO_PLAYER = "/usr/bin/afplay"  # macOS audio player
VOICE_OVER_SAMPLE_STREAM = [
    "Hey there! Welcome!",
    "I'm your AI Screen Companion.",
    "I can capture your screen, understand what you're working on, and summarize it back to you.",
    "Just ask me anything, and I'll stay in sync with your workflow.",
    "Let's get started!",
]
VOICE_OVER_WARMUP_TIMEOUT = 2.0  # seconds

# ===== VOICE PARAMETERS =====
# Speech Rate & Timing
VOICE_OVER_TALKING_SPEED = 0.75  # Cadence/Speed (0.5=slow, 0.75=natural, 1.0=normal, 2.0=very fast)
VOICE_OVER_SENTENCE_SILENCE = 0.0  # Seconds of audio silence after each sentence (0=none, 0.3=natural pause)

# Voice Expression & Quality
VOICE_OVER_CHEERFULNESS = 1.0  # Noise scale for expressiveness (0.667=monotone, 0.85=cheerful, 1.0=maximum variation)
VOICE_OVER_ARTICULATION = 1.0  # Phoneme width noise for clarity (0.5=clear/sharp, 1.0=natural, 2.0=blurry)

# Audio Quality
VOICE_OVER_VOLUME = 1.0  # Volume multiplier (0.5=quiet, 1.0=normal, 2.0=loud)
VOICE_OVER_NORMALIZE = True  # Normalize audio to prevent clipping

# Visual Streaming
VOICE_OVER_SENTENCE_PAUSE = 0.0  # Visual pause between sentences on screen (0 = no pause)

