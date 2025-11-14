"""
Optimized Gemini client with ultra-fast mode for minimum latency.
Consolidates all Gemini functionality into one clean module.
"""
import os
import sys
import base64
import time
import threading
from typing import Optional, Dict, Any
from pathlib import Path

import google.generativeai as genai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Constants
SUPPORTED_MODELS = [
    "gemini-2.5-flash-lite",  # Primary model - fastest
    "gemini-2.5-flash",       # Fallback model
]

# Global cache for persistent connections
_cache = {
    'api_key': None,
    'models': {},  # Model name -> GenerativeModel instance
    'configured': False,
}

# Lock for thread safety
_cache_lock = threading.Lock()


def get_api_key() -> str:
    """Get API key from environment with caching."""
    if _cache['api_key']:
        return _cache['api_key']

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        print("Error: GEMINI_API_KEY not found in .env file", file=sys.stderr)
        sys.exit(1)

    _cache['api_key'] = api_key
    return api_key


def get_or_create_model(model_name: str = "gemini-2.5-flash-lite") -> Any:
    """
    Get or create a cached GenerativeModel instance.
    Reuses existing instances to avoid connection overhead.
    """
    with _cache_lock:
        # Configure API once
        if not _cache['configured']:
            api_key = get_api_key()
            genai.configure(api_key=api_key)
            _cache['configured'] = True

        # Return cached model or create new one
        if model_name not in _cache['models']:
            # Optimized generation config for speed
            generation_config = {
                "temperature": 0.0,      # Deterministic for speed
                "top_p": 0.01,          # Minimal sampling
                "top_k": 1,             # Single token selection
                "max_output_tokens": 256,  # Limited for speed
                "candidate_count": 1,    # No alternatives
            }

            _cache['models'][model_name] = genai.GenerativeModel(
                model_name=model_name,
                generation_config=generation_config,
            )

        return _cache['models'][model_name]


def prewarm() -> bool:
    """Pre-warm the model for instant first request."""
    try:
        start = time.perf_counter()
        get_or_create_model()  # Just initialize the model
        elapsed = (time.perf_counter() - start) * 1000
        if elapsed < 50:
            print(f"   ⚡ Model cached ({elapsed:.0f}ms)")
        return True
    except:
        return False


def analyze_webp_bytes(
    webp_data: bytes,
    prompt: str,
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """
    Analyze WebP image bytes using Gemini API.
    Optimized for minimum latency.

    Args:
        webp_data: WebP image bytes
        prompt: Text prompt for the model
        model: Model name (default: gemini-2.5-flash-lite)
        stream: Whether to stream the response

    Returns:
        The complete response text or None if error
    """
    # Validate model
    if model not in SUPPORTED_MODELS:
        print(f"Error: Unsupported model '{model}'. Use one of: {SUPPORTED_MODELS}", file=sys.stderr)
        return None

    # Get cached model instance
    gemini_model = get_or_create_model(model)

    # Check size limit (20MB for inline requests)
    if len(webp_data) >= 20 * 1024 * 1024:
        size_mb = len(webp_data) / (1024 * 1024)
        print(f"Error: Image too large ({size_mb:.1f} MB). Max: 20 MB", file=sys.stderr)
        return None

    # Encode image
    image_base64 = base64.b64encode(webp_data).decode()

    # Build request
    contents = {
        "parts": [
            {"inline_data": {"mime_type": "image/webp", "data": image_base64}},
            {"text": prompt}
        ]
    }

    # Make request with minimal overhead
    try:
        if stream:
            # Stream for fastest time-to-first-token
            response = gemini_model.generate_content(
                contents,
                stream=True,
            )

            # Collect response
            chunks = []
            for chunk in response:
                if chunk.text:
                    print(chunk.text, end="", flush=True)
                    chunks.append(chunk.text)

            if chunks:
                print()  # Final newline
            return "".join(chunks) if chunks else ""
        else:
            # Non-streaming
            response = gemini_model.generate_content(contents)
            return response.text if response else ""

    except:
        return ""  # Silent fail for speed


# Legacy compatibility functions
def analyze_webp_bytes_sync(
    webp_data: bytes,
    prompt: str,
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """Legacy compatibility wrapper."""
    return analyze_webp_bytes(webp_data, prompt, model, stream)


def analyze_webp_bytes_ultrafast(
    webp_data: bytes,
    prompt: str,
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """Legacy compatibility wrapper for ultra-fast mode."""
    return analyze_webp_bytes(webp_data, prompt, model, stream)


def prewarm_gemini(model_name: str = "gemini-2.5-flash-lite") -> bool:
    """Legacy compatibility wrapper for pre-warming."""
    return prewarm()


def analyze_instant(webp_bytes: bytes, prompt: str = "describe") -> str:
    """Legacy compatibility wrapper for instant analysis."""
    result = analyze_webp_bytes(webp_bytes, prompt, stream=False)
    return result if result else ""


# File-based analysis functions (for backward compatibility)
def find_latest_webp(captures_dir: str = "captures") -> Optional[Path]:
    """Find the newest WebP file in the captures directory."""
    captures_path = Path(captures_dir)
    if not captures_path.exists():
        return None

    webp_files = list(captures_path.glob("*.webp"))
    if not webp_files:
        return None

    # Sort by modification time, newest first
    return max(webp_files, key=lambda p: p.stat().st_mtime)


def analyze_latest_capture_inline_sync(
    prompt: str,
    captures_dir: str = "captures",
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """
    Analyze the latest WebP capture using Gemini API.
    Legacy compatibility function for file-based analysis.
    """
    # Find latest WebP
    latest_webp = find_latest_webp(captures_dir)
    if not latest_webp:
        print(f"Error: No WebP files found in {captures_dir}/", file=sys.stderr)
        return None

    # Read file
    try:
        with open(latest_webp, "rb") as f:
            webp_data = f.read()
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        return None

    # Analyze
    return analyze_webp_bytes(webp_data, prompt, model, stream)