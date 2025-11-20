#!/usr/bin/env python3
"""
Live test with actual Gemini API call to verify persona is applied.
This creates a minimal test image and calls analyze_assistant_request.
"""
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from vision.gemini import analyze_assistant_request, prewarm
import config as app_config


def test_live_persona():
    """Test with actual Gemini API call to verify persona application."""

    print("=" * 70)
    print("LIVE PERSONA TEST - Calling Gemini API")
    print("=" * 70)

    # Warm up the connection
    print("\n1. Warming up Gemini connection...")
    prewarm()

    # Create minimal 1x1 WebP image for testing
    # This is a valid WebP with single pixel
    test_image = b'RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00\x30\x01\x00\x9d\x01\x2a\x01\x00\x01\x00\x02\x00\x34\x25\xa4\x00\x03p\x00\xfe\xfb\x94\x00\x00'

    # Test prompt that should trigger the assistant persona
    user_question = "I see a blank desktop. What should I do next?"

    print(f"\n2. Calling analyze_assistant_request()...")
    print(f"   User question: '{user_question}'")
    print(f"   Expecting: Charming female assistant persona with short, action-oriented response")
    print("\n3. Response from Gemini:\n")
    print("   " + "-" * 66)

    # Call the assistant (will stream and print response)
    response = analyze_assistant_request(
        image_bytes=test_image,
        user_text=user_question,
        model=app_config.ASSISTANT_MODEL_ID,
        stream=True
    )

    print("   " + "-" * 66)

    if not response:
        print("\n❌ ERROR: No response from Gemini API")
        return False

    print(f"\n4. Analysis of response:")
    print(f"   Length: {len(response)} characters")

    # Check for persona indicators
    persona_markers = {
        "Action-oriented (imperatives)": any(word in response.lower() for word in ["click", "press", "open", "right-click"]),
        "Short/concise": len(response) < 300,
        "Bullet points or list format": "\n-" in response or "\n•" in response or "•" in response,
        "Second person (you/your)": "you" in response.lower() or "your" in response.lower(),
        "Friendly tone": any(word in response.lower() for word in ["click", "easy", "just", "try"]),
    }

    print(f"\n   Persona indicators found:")
    for indicator, present in persona_markers.items():
        status = "✅" if present else "❌"
        print(f"     {status} {indicator}: {present}")

    persona_score = sum(1 for v in persona_markers.values() if v) / len(persona_markers)
    print(f"\n   Persona Score: {persona_score*100:.0f}%")

    if persona_score >= 0.6:
        print("\n✅ RESULT: Persona is being applied! Response shows assistant characteristics.")
        return True
    else:
        print("\n⚠️  WARNING: Response may not fully reflect the persona.")
        print("   The model may need stronger prompting or different generation parameters.")
        return False


if __name__ == "__main__":
    try:
        success = test_live_persona()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
