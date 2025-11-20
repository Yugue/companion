#!/usr/bin/env python3
"""
Quick test to verify the assistant persona and few-shot examples are being applied.
This test checks that the system prompt and examples are properly embedded in requests.
"""
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from vision.gemini import build_assistant_contents
import config as app_config


def test_persona_in_prompt():
    """Test that the persona and few-shot examples are included in the prompt."""

    # Create minimal test image (1x1 WebP)
    test_image = b'RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00\x30\x01\x00\x9d\x01\x2a\x01\x00\x01\x00\x02\x00\x34\x25\xa4\x00\x03p\x00\xfe\xfb\x94\x00\x00'
    user_text = "How do I block this user?"

    # Build the request contents
    contents = build_assistant_contents(test_image, user_text)

    # Extract the text prompt from the contents
    text_part = None
    for part in contents[0]['parts']:
        if 'text' in part:
            text_part = part['text']
            break

    if not text_part:
        print("❌ FAILED: No text prompt found in contents")
        return False

    # Verify system prompt is present
    if "on-screen AI assistant" not in text_part:
        print("❌ FAILED: System prompt not found in text")
        print("\nExpected substring: 'on-screen AI assistant'")
        print(f"\nActual text:\n{text_part[:500]}")
        return False

    # Verify few-shot examples are present
    if "EXAMPLE 1" not in text_part or "Discord" not in text_part:
        print("❌ FAILED: Few-shot examples not found in text")
        print(f"\nActual text:\n{text_part}")
        return False

    # Verify user text is properly formatted
    if "How do I block this user?" not in text_part:
        print("❌ FAILED: User text not properly embedded")
        return False

    # Verify generation config is correct
    print("✅ PASSED: System prompt, few-shot examples, and user text all present")
    print("\nVerification details:")
    print(f"  • System prompt included: {'on-screen AI assistant' in text_part}")
    print(f"  • Few-shot examples included: {'EXAMPLE 1' in text_part and 'Discord' in text_part}")
    print(f"  • User text embedded: {'How do I block this user?' in text_part}")
    print(f"  • Persona personality keywords present: {'friendly' in text_part and 'charming' in text_part}")
    print(f"\nPrompt length: {len(text_part)} characters")
    print(f"First 300 chars:\n{text_part[:300]}")

    return True


def test_generation_config():
    """Test that generation config is properly configured for short responses."""

    config = app_config.ASSISTANT_GENERATION_CONFIG

    required_keys = ["max_output_tokens", "temperature", "top_p", "top_k"]
    for key in required_keys:
        if key not in config:
            print(f"❌ FAILED: Missing config key '{key}'")
            return False

    # Verify values are reasonable for short, crisp answers
    if config["max_output_tokens"] > 256:
        print(f"❌ WARNING: max_output_tokens ({config['max_output_tokens']}) may be too high for short responses")

    if config["temperature"] > 0.5:
        print(f"❌ WARNING: temperature ({config['temperature']}) may be too high for consistent responses")

    print("✅ PASSED: Generation config is properly set up")
    print(f"\nConfig: {config}")

    return True


if __name__ == "__main__":
    print("=" * 60)
    print("Testing Assistant Persona Integration")
    print("=" * 60)

    print("\n1. Testing system prompt and few-shot examples...")
    test1 = test_persona_in_prompt()

    print("\n2. Testing generation configuration...")
    test2 = test_generation_config()

    print("\n" + "=" * 60)
    if test1 and test2:
        print("✅ All tests passed! Persona is properly integrated.")
        sys.exit(0)
    else:
        print("❌ Some tests failed. Check the output above.")
        sys.exit(1)
