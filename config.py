"""
Configuration settings for AI Screen Companion
Central location for all default values and settings
"""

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

# ========== WORKFLOW SETTINGS ==========

# Delay between automatic workflow steps (seconds)
AUTO_WORKFLOW_DELAY = 0.0  # No delay for maximum speed in fast mode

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
WHISPER_MODEL_SIZE = "tiny"  # Using tiny for minimal latency

# Voice recognition language
VOICE_LANGUAGE = "en"

# Voice activity detection threshold (RMS energy)
VAD_ENERGY_THRESHOLD = 300

# Silence duration to end sentence (seconds)
VAD_SILENCE_DURATION = 1.5  # Increased for more natural speech pauses

# Minimum speech duration to process (seconds)
MIN_SPEECH_DURATION = 0.5
