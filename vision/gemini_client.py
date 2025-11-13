"""
Latency-optimized Gemini vision client for WebP screenshot analysis.
Supports streaming responses and inline bytes transmission.
"""
import os
import sys
import base64
import mimetypes
import time
from pathlib import Path
from typing import Optional
import asyncio

import google.generativeai as genai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Constants
MAX_INLINE_SIZE = 20 * 1024 * 1024  # 20 MB limit for inline requests
SUPPORTED_MODELS = ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
DEFAULT_MODEL = "gemini-2.5-flash-lite"


def get_api_key() -> str:
    """Get API key from environment with validation."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        print("Error: GEMINI_API_KEY not found or not configured in .env file", file=sys.stderr)
        print("Please set GEMINI_API_KEY in the .env file at the repository root", file=sys.stderr)
        sys.exit(1)
    return api_key


def find_latest_webp(captures_dir: str = "captures") -> Optional[Path]:
    """Find the newest WebP file in the captures directory."""
    captures_path = Path(captures_dir)
    if not captures_path.exists():
        return None

    webp_files = list(captures_path.glob("*.webp"))
    if not webp_files:
        return None

    # Sort by modification time, newest first
    latest = max(webp_files, key=lambda p: p.stat().st_mtime)
    return latest


def validate_webp_file(file_path: Path) -> tuple[bool, str]:
    """
    Validate WebP file constraints.
    Returns (is_valid, error_message).
    """
    # Check file extension
    if file_path.suffix.lower() != ".webp":
        return False, f"File must be .webp, got {file_path.suffix}"

    # Check MIME type
    mime_type, _ = mimetypes.guess_type(str(file_path))
    if mime_type != "image/webp":
        return False, f"MIME type must be image/webp, got {mime_type}"

    # Check file size
    file_size = file_path.stat().st_size
    if file_size >= MAX_INLINE_SIZE:
        size_mb = file_size / (1024 * 1024)
        return False, (
            f"Inline requests must be < 20 MB. Current size: {size_mb:.1f} MB. "
            "Downscale/compress the image or use the Files API."
        )

    return True, ""


async def analyze_latest_capture_inline(
    prompt: str,
    captures_dir: str = "captures",
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """
    Analyze the latest WebP capture using Gemini API with inline bytes.

    Args:
        prompt: Text prompt for the model
        captures_dir: Directory containing WebP captures
        model: Gemini model to use
        stream: Whether to stream the response

    Returns:
        The complete response text or None if error
    """
    # Validate model
    if model not in SUPPORTED_MODELS:
        print(f"Error: Unsupported model '{model}'. Use one of: {SUPPORTED_MODELS}", file=sys.stderr)
        return None

    # Find latest WebP
    latest_webp = find_latest_webp(captures_dir)
    if not latest_webp:
        print(f"Error: No WebP files found in {captures_dir}/", file=sys.stderr)
        return None

    # Validate file
    is_valid, error_msg = validate_webp_file(latest_webp)
    if not is_valid:
        print(f"Error: {error_msg}", file=sys.stderr)
        return None

    # Get API key and configure
    api_key = get_api_key()
    genai.configure(api_key=api_key)

    # Read and encode image
    with open(latest_webp, "rb") as f:
        image_bytes = f.read()
    image_base64 = base64.b64encode(image_bytes).decode()

    # Build request
    generation_config = {
        "temperature": 0.7,
        "top_p": 0.95,
        "top_k": 40,
        "max_output_tokens": 2048,
    }

    # Initialize model
    gemini_model = genai.GenerativeModel(
        model_name=model,
        generation_config=generation_config,
    )

    # Create content
    contents = {
        "parts": [
            {"inline_data": {"mime_type": "image/webp", "data": image_base64}},
            {"text": prompt}
        ]
    }

    # Generate with retry logic
    max_retries = 2
    retry_delay = 1.0
    full_response = []

    for attempt in range(max_retries + 1):
        try:
            if stream:
                # Streaming response
                response = gemini_model.generate_content(
                    contents,
                    stream=True,
                )

                for chunk in response:
                    if chunk.text:
                        print(chunk.text, end="", flush=True)
                        full_response.append(chunk.text)

                if full_response:
                    print()  # Final newline
                return "".join(full_response)

            else:
                # Non-streaming response
                response = gemini_model.generate_content(contents)
                return response.text

        except Exception as e:
            error_str = str(e)

            # Check for rate limit or server errors
            if "429" in error_str or "5" in error_str[:1]:
                if attempt < max_retries:
                    wait_time = retry_delay * (2 ** attempt)
                    print(f"Rate limited or server error. Retrying in {wait_time}s...", file=sys.stderr)
                    time.sleep(wait_time)
                    continue

            # Auth error
            if "401" in error_str or "403" in error_str:
                print(f"Authentication error: {error_str}", file=sys.stderr)
                print("Please check your GEMINI_API_KEY in .env", file=sys.stderr)
                return None

            # Other errors
            print(f"Error calling Gemini API: {error_str}", file=sys.stderr)
            return None

    print("Max retries exceeded", file=sys.stderr)
    return None


# Synchronous wrapper for backward compatibility
def analyze_latest_capture_inline_sync(
    prompt: str,
    captures_dir: str = "captures",
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """Synchronous wrapper for analyze_latest_capture_inline."""
    return asyncio.run(analyze_latest_capture_inline(prompt, captures_dir, model, stream))


def analyze_webp_bytes_sync(
    webp_data: bytes,
    prompt: str,
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """
    Analyze WebP image bytes directly using Gemini API.

    Args:
        webp_data: WebP image bytes
        prompt: Text prompt for the model
        model: Gemini model to use
        stream: Whether to stream the response

    Returns:
        The complete response text or None if error
    """
    # Validate model
    if model not in SUPPORTED_MODELS:
        print(f"Error: Unsupported model '{model}'. Use one of: {SUPPORTED_MODELS}", file=sys.stderr)
        return None

    # Validate size
    if len(webp_data) >= MAX_INLINE_SIZE:
        size_mb = len(webp_data) / (1024 * 1024)
        print(f"Error: WebP data too large ({size_mb:.1f} MB). Max: 20 MB", file=sys.stderr)
        return None

    # Get API key and configure
    api_key = get_api_key()
    genai.configure(api_key=api_key)

    # Encode image
    image_base64 = base64.b64encode(webp_data).decode()

    # Build request
    generation_config = {
        "temperature": 0.7,
        "top_p": 0.95,
        "top_k": 40,
        "max_output_tokens": 2048,
    }

    # Initialize model
    gemini_model = genai.GenerativeModel(
        model_name=model,
        generation_config=generation_config,
    )

    # Create content
    contents = {
        "parts": [
            {"inline_data": {"mime_type": "image/webp", "data": image_base64}},
            {"text": prompt}
        ]
    }

    # Generate with retry logic
    max_retries = 2
    retry_delay = 1.0
    full_response = []

    for attempt in range(max_retries + 1):
        try:
            if stream:
                # Streaming response
                response = gemini_model.generate_content(
                    contents,
                    stream=True,
                )

                for chunk in response:
                    if chunk.text:
                        print(chunk.text, end="", flush=True)
                        full_response.append(chunk.text)

                if full_response:
                    print()  # Final newline
                return "".join(full_response)

            else:
                # Non-streaming response
                response = gemini_model.generate_content(contents)
                return response.text

        except Exception as e:
            error_str = str(e)

            # Check for rate limit or server errors
            if "429" in error_str or "5" in error_str[:1]:
                if attempt < max_retries:
                    wait_time = retry_delay * (2 ** attempt)
                    print(f"Rate limited or server error. Retrying in {wait_time}s...", file=sys.stderr)
                    time.sleep(wait_time)
                    continue

            # For other errors or final attempt
            print(f"Error: {e}", file=sys.stderr)
            return None

    print("Max retries exceeded", file=sys.stderr)
    return None