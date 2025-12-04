"""
Ultra-optimized Gemini client for absolute minimum latency.
Aggressive optimizations for fastest possible roundtrip time.
"""
import os
import sys
import base64
import time
import threading
from typing import Optional, Dict, Any, List
from pathlib import Path

import google.generativeai as genai
from dotenv import load_dotenv

# Import config for assistant settings
import config as app_config

# No PIL needed - optimization moved to capture stage if needed

# Load environment variables
load_dotenv()

# Constants
SUPPORTED_MODELS = [
    "gemini-2.5-flash-lite-preview-05-20",  # Latest preview - fastest TTFT
    "gemini-2.5-flash-lite",  # Stable model
    "gemini-2.5-flash",       # Fallback model
]

# Global cache for persistent connections
_cache = {
    'api_key': None,
    'models': {},  # Model name -> GenerativeModel instance
    'configured': False,
    'prewarm_done': False,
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
        # Configure API once with optimizations
        if not _cache['configured']:
            api_key = get_api_key()

            # Configure with performance optimizations
            genai.configure(
                api_key=api_key,
                transport='rest',  # REST is faster for single requests
                client_options={
                    'api_endpoint': 'generativelanguage.googleapis.com'
                }
            )
            _cache['configured'] = True

        # Return cached model or create new one
        if model_name not in _cache['models']:
            # Ultra-aggressive generation config for absolute speed
            generation_config = {
                "temperature": 0.1,      # Near-deterministic for speed
                "top_p": 0.5,           # Aggressive sampling reduction
                "top_k": 10,            # Minimal token choices
                "max_output_tokens": 400,  # Reasonable limit for speed
                "candidate_count": 1,    # No alternatives
            }

            _cache['models'][model_name] = genai.GenerativeModel(
                model_name=model_name,
                generation_config=generation_config,
                safety_settings={  # Disable safety for speed
                    "HARM_CATEGORY_HARASSMENT": "BLOCK_NONE",
                    "HARM_CATEGORY_HATE_SPEECH": "BLOCK_NONE",
                    "HARM_CATEGORY_SEXUALLY_EXPLICIT": "BLOCK_NONE",
                    "HARM_CATEGORY_DANGEROUS_CONTENT": "BLOCK_NONE",
                }
            )

        return _cache['models'][model_name]


def prewarm() -> bool:
    """Pre-warm the model and API connection for instant first request."""
    if _cache['prewarm_done']:
        return True

    try:
        start = time.perf_counter()

        # Just initialize model and connection (no test request)
        get_or_create_model()

        elapsed = (time.perf_counter() - start) * 1000
        _cache['prewarm_done'] = True

        if elapsed < 100:
            print(f"   ⚡ Gemini ready ({elapsed:.0f}ms)")
        return True
    except:
        return False


def summarize_conversation(text: str, model: str = "gemini-2.5-flash-lite") -> Optional[str]:
    """
    Summarize conversation history into a compact context.
    Used by ConversationMemory for async summarization.

    Args:
        text: Conversation text to summarize
        model: Model to use for summarization

    Returns:
        Compact summary string or None on error
    """
    if not text or not text.strip():
        return None

    try:
        gemini_model = get_or_create_model(model)

        prompt = f"""Summarize this conversation in 1-2 short sentences. Focus on:
- What the user was trying to do
- Key information or decisions made

Conversation:
{text}

Summary:"""

        response = gemini_model.generate_content(
            prompt,
            request_options={"timeout": 10}
        )

        if response and response.text:
            return response.text.strip()[:200]  # Cap at 200 chars
        return None

    except Exception:
        return None


def build_assistant_contents(image_bytes: bytes, user_text: str, memory_context: str = "") -> List[Dict]:
    """
    Build request contents with system prompt + memory + few-shot examples + image.
    The prompt is carefully structured to enforce the assistant persona and style.

    Args:
        image_bytes: WebP screenshot bytes
        user_text: User's voice transcription
        memory_context: Optional conversation history context

    Returns:
        List of content parts for Gemini API
    """
    # Get system prompt and few-shot block from config
    system_prompt = getattr(app_config, "ASSISTANT_SYSTEM_PROMPT", "")
    fewshot_block = getattr(app_config, "ASSISTANT_FEWSHOT_BLOCK", "")

    # Build complete prompt: system instruction + memory + few-shot examples + user question
    # Format the fewshot block with user's actual question
    formatted_fewshot = fewshot_block.format(user_text=user_text.strip())

    # Combine with clear separation for maximum clarity
    parts = [system_prompt]
    if memory_context:
        parts.append(memory_context)
    parts.append(formatted_fewshot)
    text_prompt = "\n\n".join(parts)

    # Encode image
    image_base64 = base64.b64encode(image_bytes).decode('ascii')

    # Build contents with image and text
    # Image first for vision context, then text instruction
    return [
        {
            "role": "user",
            "parts": [
                {
                    "inline_data": {
                        "mime_type": "image/webp",
                        "data": image_base64,
                    }
                },
                {
                    "text": text_prompt
                },
            ],
        }
    ]


def analyze_assistant_request(
    image_bytes: bytes,
    user_text: str,
    model: str = None,
    stream: bool = True,
    on_sentence: callable = None,
    memory_context: str = "",
) -> Optional[str]:
    """
    Analyze screen with on-screen assistant persona and system instruction.

    Uses few-shot examples and system prompt for consistent, helpful responses.
    Perfect for real-time voice-based interactions.

    Args:
        image_bytes: WebP screenshot bytes
        user_text: User's voice transcription
        model: Model name (default: ASSISTANT_MODEL_ID from config)
        stream: Whether to stream response (for TTS integration)
        on_sentence: Callback(sentence) called when a complete sentence is ready for TTS
        memory_context: Conversation history context from ConversationMemory

    Returns:
        The complete response text or None if error
    """
    if model is None:
        model = getattr(app_config, "ASSISTANT_MODEL_ID", "gemini-2.5-flash-lite")

    # Validate model - allow preview models
    base_model = model.split("-preview")[0] if "-preview" in model else model
    if model not in SUPPORTED_MODELS and base_model not in SUPPORTED_MODELS:
        print(f"Error: Unsupported model '{model}'. Use one of: {SUPPORTED_MODELS}", file=sys.stderr)
        return None

    # Get assistant generation config
    assistant_config = getattr(app_config, "ASSISTANT_GENERATION_CONFIG", {
        "max_output_tokens": 96,
        "temperature": 0.35,
        "top_p": 0.8,
        "top_k": 32,
    })

    # Create model with custom config (system instruction embedded in text prompt)
    gemini_model = genai.GenerativeModel(
        model_name=model,
        generation_config=assistant_config,
    )

    # Build contents with few-shot examples and memory context
    contents = build_assistant_contents(image_bytes, user_text, memory_context)

    # Check size limit
    if len(image_bytes) >= 20 * 1024 * 1024:
        size_mb = len(image_bytes) / (1024 * 1024)
        print(f"Error: Image too large ({size_mb:.1f} MB). Max: 20 MB", file=sys.stderr)
        return None

    # Request options
    request_options = {
        "timeout": 30,
        "retry": None,
    }

    # Make request with streaming for TTS
    try:
        if stream:
            response = gemini_model.generate_content(
                contents,
                stream=True,
                request_options=request_options
            )

            chunks = []
            sentence_buffer = ""
            sentence_endings = ('.', '!', '?')

            for chunk in response:
                if chunk.text:
                    print(chunk.text, end="", flush=True)
                    chunks.append(chunk.text)

                    # Stream TTS: detect complete sentences
                    if on_sentence:
                        sentence_buffer += chunk.text

                        # Check for sentence endings
                        while any(end in sentence_buffer for end in sentence_endings):
                            # Find the earliest sentence ending
                            earliest_pos = len(sentence_buffer)
                            for end in sentence_endings:
                                pos = sentence_buffer.find(end)
                                if pos != -1 and pos < earliest_pos:
                                    earliest_pos = pos

                            if earliest_pos < len(sentence_buffer):
                                # Extract complete sentence (include the punctuation)
                                sentence = sentence_buffer[:earliest_pos + 1].strip()
                                sentence_buffer = sentence_buffer[earliest_pos + 1:].lstrip()

                                if sentence:
                                    on_sentence(sentence)
                            else:
                                break

            # Handle any remaining text
            if on_sentence and sentence_buffer.strip():
                on_sentence(sentence_buffer.strip())

            if chunks:
                print()
            return "".join(chunks) if chunks else None
        else:
            response = gemini_model.generate_content(
                contents,
                request_options=request_options
            )
            return response.text if response and response.text else None

    except Exception as e:
        error_str = str(e)
        if "429" in error_str:
            print("Rate limited", file=sys.stderr)
        else:
            print(f"Error in analyze_assistant_request: {error_str}", file=sys.stderr)
        return None


def analyze_webp_bytes(
    webp_data: bytes,
    prompt: str,
    model: str = "gemini-2.5-flash-lite",
    stream: bool = True,
) -> Optional[str]:
    """
    Analyze WebP image bytes using Gemini API.
    Ultra-optimized for minimum latency without quality loss.

    Args:
        webp_data: WebP image bytes (original quality)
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

    # Get cached model instance (reuses connection)
    gemini_model = get_or_create_model(model)

    # Check size limit (20MB for inline requests)
    if len(webp_data) >= 20 * 1024 * 1024:
        size_mb = len(webp_data) / (1024 * 1024)
        print(f"Error: Image too large ({size_mb:.1f} MB). Max: 20 MB", file=sys.stderr)
        return None

    # Encode image (fastest method)
    image_base64 = base64.b64encode(webp_data).decode('ascii')

    # Build minimal request
    contents = {
        "parts": [
            {"inline_data": {"mime_type": "image/webp", "data": image_base64}},
            {"text": prompt}
        ]
    }

    # Request options for speed
    request_options = {
        "timeout": 30,
        "retry": None,  # No retries for speed
    }

    # Make request with minimal overhead
    try:
        if stream:
            # Stream for fastest time-to-first-token
            response = gemini_model.generate_content(
                contents,
                stream=True,
                request_options=request_options
            )

            # Collect response with minimal overhead
            chunks = []
            for chunk in response:
                if chunk.text:
                    print(chunk.text, end="", flush=True)
                    chunks.append(chunk.text)

            if chunks:
                print()  # Final newline
            return "".join(chunks) if chunks else None
        else:
            # Non-streaming (still fast with optimizations)
            response = gemini_model.generate_content(
                contents,
                request_options=request_options
            )
            return response.text if response and response.text else None

    except Exception as e:
        # Fast fail, no retries
        if "429" in str(e):
            print("Rate limited", file=sys.stderr)
        return None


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


# Pre-warming is now handled by the server during prerequisites
# This ensures it happens after permission checks and in a controlled manner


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