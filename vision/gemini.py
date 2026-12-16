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

    # Check size limit
    if len(image_bytes) >= 20 * 1024 * 1024:
        size_mb = len(image_bytes) / (1024 * 1024)
        print(f"Error: Image too large ({size_mb:.1f} MB). Max: 20 MB", file=sys.stderr)
        return None

    # Build the request only after the screenshot has passed validation.
    gemini_model = genai.GenerativeModel(
        model_name=model,
        generation_config=assistant_config,
    )
    contents = build_assistant_contents(image_bytes, user_text, memory_context)

    # Request options
    request_options = {
        "timeout": 30,
        "retry": None,
    }

    # Helper function to print detailed error
    def print_detailed_error(e: Exception):
        error_type = type(e).__name__
        error_str = str(e)

        details = [f"Type: {error_type}", f"Message: {error_str}"]

        # Check for HTTP status codes
        if hasattr(e, 'code'):
            details.append(f"Code: {e.code}")
        if hasattr(e, 'status_code'):
            details.append(f"Status: {e.status_code}")
        if hasattr(e, 'reason'):
            details.append(f"Reason: {e.reason}")

        # Check for response details
        if hasattr(e, 'response'):
            resp = e.response
            if hasattr(resp, 'status_code'):
                details.append(f"HTTP Status: {resp.status_code}")
            if hasattr(resp, 'text'):
                try:
                    resp_text = resp.text[:500] if len(resp.text) > 500 else resp.text
                    details.append(f"Response: {resp_text}")
                except:
                    pass

        # Check for grpc details
        if hasattr(e, 'details') and callable(e.details):
            details.append(f"Details: {e.details()}")

        # Check for cause/context
        if hasattr(e, '__cause__') and e.__cause__:
            details.append(f"Cause: {type(e.__cause__).__name__}: {e.__cause__}")
        if hasattr(e, '__context__') and e.__context__ and e.__context__ != e.__cause__:
            details.append(f"Context: {type(e.__context__).__name__}: {e.__context__}")

        # Format and print error
        if "429" in error_str:
            print("Rate limited by Gemini API", file=sys.stderr)
        elif "streaming response" in error_str.lower():
            print(f"\n{'='*60}", file=sys.stderr)
            print("GEMINI STREAMING ERROR", file=sys.stderr)
            print('='*60, file=sys.stderr)
            for detail in details:
                print(f"  {detail}", file=sys.stderr)
            print('='*60, file=sys.stderr)
        elif "finish_reason" in error_str.lower() or "valid `Part`" in error_str:
            print(f"\n{'='*60}", file=sys.stderr)
            print("GEMINI EMPTY RESPONSE ERROR", file=sys.stderr)
            print('='*60, file=sys.stderr)
            for detail in details:
                print(f"  {detail}", file=sys.stderr)
            print('='*60, file=sys.stderr)
            print("Tip: Model returned no content. Possible causes:", file=sys.stderr)
            print("  - Request blocked by safety filters", file=sys.stderr)
            print("  - Prompt unclear or empty", file=sys.stderr)
            print("  - API-side issue", file=sys.stderr)
        else:
            print(f"\n{'='*60}", file=sys.stderr)
            print("GEMINI API ERROR", file=sys.stderr)
            print('='*60, file=sys.stderr)
            for detail in details:
                print(f"  {detail}", file=sys.stderr)
            print('='*60, file=sys.stderr)

    # Retry logic for transient errors
    max_retries = 2

    for attempt in range(max_retries + 1):
        chunks = []
        try:
            if stream:
                response = gemini_model.generate_content(
                    contents,
                    stream=True,
                    request_options=request_options
                )

                sentence_buffer = ""
                sentence_endings = ('.', '!', '?')

                for chunk in response:
                    # Check for valid text in chunk
                    chunk_text = None
                    try:
                        chunk_text = chunk.text
                    except ValueError as ve:
                        # Handle "no valid Part" error in streaming
                        if "valid `Part`" in str(ve) or "finish_reason" in str(ve):
                            if chunks:
                                break  # Use what we have
                            # Debug info
                            finish_info = ""
                            if hasattr(chunk, 'candidates') and chunk.candidates:
                                cand = chunk.candidates[0]
                                if hasattr(cand, 'finish_reason'):
                                    finish_info = f" (finish_reason={cand.finish_reason})"
                                if hasattr(cand, 'safety_ratings'):
                                    finish_info += f" safety={cand.safety_ratings}"
                            print(f"Warning: Empty chunk{finish_info}", file=sys.stderr)
                            continue
                        raise

                    if chunk_text:
                        print(chunk_text, end="", flush=True)
                        chunks.append(chunk_text)

                        # Stream TTS: detect complete sentences
                        if on_sentence:
                            sentence_buffer += chunk_text

                            while any(end in sentence_buffer for end in sentence_endings):
                                earliest_pos = len(sentence_buffer)
                                for end in sentence_endings:
                                    pos = sentence_buffer.find(end)
                                    if pos != -1 and pos < earliest_pos:
                                        earliest_pos = pos

                                if earliest_pos < len(sentence_buffer):
                                    sentence = sentence_buffer[:earliest_pos + 1].strip()
                                    sentence_buffer = sentence_buffer[earliest_pos + 1:].lstrip()
                                    if sentence:
                                        on_sentence(sentence)
                                else:
                                    break

                # Handle remaining text
                if on_sentence and sentence_buffer.strip():
                    on_sentence(sentence_buffer.strip())

                if chunks:
                    print()
                    return "".join(chunks)

                # No chunks - retry if possible
                if attempt < max_retries:
                    print(f"Warning: No content, retrying ({attempt + 1}/{max_retries})...", file=sys.stderr)
                    time.sleep(0.5)
                    continue
                return None

            else:
                response = gemini_model.generate_content(
                    contents,
                    request_options=request_options
                )

                if response:
                    try:
                        text = response.text
                        if text:
                            return text
                    except ValueError:
                        # Empty response - get debug info
                        if hasattr(response, 'candidates') and response.candidates:
                            cand = response.candidates[0]
                            fr = getattr(cand, 'finish_reason', 'unknown')
                            sr = getattr(cand, 'safety_ratings', [])
                            print(f"Warning: Empty response (finish_reason={fr})", file=sys.stderr)
                            if sr:
                                print(f"  Safety: {sr}", file=sys.stderr)

                        if attempt < max_retries:
                            print(f"Retrying ({attempt + 1}/{max_retries})...", file=sys.stderr)
                            time.sleep(0.5)
                            continue
                return None

        except Exception as e:
            error_str = str(e)

            if chunks:
                # The user has already seen or heard part of this response.
                # Retrying would replay the beginning of the answer.
                print()
                print(f"Warning: Gemini stream ended early ({type(e).__name__})", file=sys.stderr)
                return "".join(chunks)

            # Check for retryable errors
            is_retryable = (
                "streaming response" in error_str.lower() or
                "400" in error_str or
                "503" in error_str or
                "timeout" in error_str.lower()
            )

            if is_retryable and attempt < max_retries:
                print(f"Warning: {type(e).__name__}, retrying ({attempt + 1}/{max_retries})...", file=sys.stderr)
                time.sleep(0.5 * (attempt + 1))
                continue

            # If streaming failed, try non-streaming for better error details
            if stream and "streaming" in error_str.lower():
                print("Falling back to non-streaming mode for error details...", file=sys.stderr)
                try:
                    response = gemini_model.generate_content(
                        contents,
                        stream=False,
                        request_options={"timeout": 30}
                    )
                    # If this works, return the result
                    if response:
                        try:
                            text = response.text
                            if text:
                                print(text)
                                if on_sentence:
                                    on_sentence(text)
                                return text
                        except ValueError:
                            pass
                    # Check for blocking/safety info
                    if hasattr(response, 'prompt_feedback'):
                        pf = response.prompt_feedback
                        print(f"Prompt feedback: {pf}", file=sys.stderr)
                    if hasattr(response, 'candidates') and response.candidates:
                        cand = response.candidates[0]
                        fr = getattr(cand, 'finish_reason', None)
                        sr = getattr(cand, 'safety_ratings', None)
                        print(f"Finish reason: {fr}", file=sys.stderr)
                        if sr:
                            print(f"Safety ratings: {sr}", file=sys.stderr)
                except Exception as fallback_err:
                    print(f"Non-streaming also failed: {type(fallback_err).__name__}: {fallback_err}", file=sys.stderr)

            # Print detailed error
            print_detailed_error(e)
            return None

    # Should not reach here, but just in case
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
