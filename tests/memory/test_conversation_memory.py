"""
Unit tests for ConversationMemory.
Tests essential functionality: turns, sliding window, context generation, and async summarization.
"""

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from memory.conversation_memory import ConversationMemory, Turn


class TestConversationMemoryBasics(unittest.TestCase):
    """Test basic turn management"""

    def test_add_single_turn(self):
        """Adding a turn stores user and assistant text"""
        memory = ConversationMemory()
        memory.add_turn("Hello", "Hi there!")

        self.assertEqual(memory.turn_count, 1)
        self.assertTrue(memory.has_context)

    def test_add_multiple_turns(self):
        """Multiple turns are stored correctly"""
        memory = ConversationMemory()
        memory.add_turn("Question 1", "Answer 1")
        memory.add_turn("Question 2", "Answer 2")
        memory.add_turn("Question 3", "Answer 3")

        self.assertEqual(memory.turn_count, 3)

    def test_empty_memory_has_no_context(self):
        """Fresh memory reports no context"""
        memory = ConversationMemory()

        self.assertFalse(memory.has_context)
        self.assertEqual(memory.get_context(), "")

    def test_clear_memory(self):
        """Clear removes all turns and summary"""
        memory = ConversationMemory()
        memory.add_turn("Test", "Response")
        memory.clear()

        self.assertEqual(memory.turn_count, 0)
        self.assertFalse(memory.has_context)


class TestContextGeneration(unittest.TestCase):
    """Test context string generation"""

    def test_context_includes_recent_turns(self):
        """Context includes recent conversation turns"""
        memory = ConversationMemory()
        memory.add_turn("What's this?", "It's a button.")
        memory.add_turn("How do I click it?", "Just click on it.")

        context = memory.get_context()

        self.assertIn("What's this?", context)
        self.assertIn("It's a button.", context)
        self.assertIn("How do I click it?", context)
        self.assertIn("Just click on it.", context)

    def test_context_format(self):
        """Context has expected format with User/Assistant labels"""
        memory = ConversationMemory()
        memory.add_turn("Hello", "Hi!")

        context = memory.get_context()

        self.assertIn("User: Hello", context)
        self.assertIn("Assistant: Hi!", context)

    def test_context_includes_summary_when_present(self):
        """Context includes summary block when available"""
        memory = ConversationMemory()
        memory._summary = "User was asking about VS Code."
        memory.add_turn("What next?", "Try the terminal.")

        context = memory.get_context()

        self.assertIn("[Previous context:", context)
        self.assertIn("VS Code", context)


class TestSlidingWindow(unittest.TestCase):
    """Test sliding window behavior"""

    def test_keeps_recent_turns_only(self):
        """Only MAX_RECENT_TURNS are kept after summarization"""
        # Use a mock summarizer that returns immediately
        mock_summarizer = Mock(return_value="Summary of old turns")
        memory = ConversationMemory(summarizer_fn=mock_summarizer)

        # Add more turns than threshold
        for i in range(7):
            memory.add_turn(f"Question {i}", f"Answer {i}")

        # Wait for async summarization
        time.sleep(0.5)

        # Should only have MAX_RECENT_TURNS left
        self.assertLessEqual(memory.turn_count, ConversationMemory.MAX_RECENT_TURNS)

    def test_below_threshold_no_summarization(self):
        """No summarization triggered below threshold"""
        mock_summarizer = Mock(return_value="Should not be called")
        memory = ConversationMemory(summarizer_fn=mock_summarizer)

        # Add fewer turns than threshold
        for i in range(3):
            memory.add_turn(f"Q{i}", f"A{i}")

        time.sleep(0.2)

        # Summarizer should not have been called
        mock_summarizer.assert_not_called()


class TestAsyncSummarization(unittest.TestCase):
    """Test async summarization behavior"""

    def test_summarization_runs_async(self):
        """Summarization doesn't block add_turn"""
        # Slow summarizer to prove async behavior
        def slow_summarizer(text):
            time.sleep(0.3)
            return "Summary"

        memory = ConversationMemory(summarizer_fn=slow_summarizer)

        start = time.perf_counter()
        for i in range(6):
            memory.add_turn(f"Q{i}", f"A{i}")
        elapsed = time.perf_counter() - start

        # Should complete quickly (not waiting for summarization)
        self.assertLess(elapsed, 0.2)

    def test_summarization_updates_summary(self):
        """After summarization, summary is populated"""
        mock_summarizer = Mock(return_value="Compressed context here")
        memory = ConversationMemory(summarizer_fn=mock_summarizer)

        for i in range(6):
            memory.add_turn(f"Q{i}", f"A{i}")

        # Wait for async summarization
        time.sleep(0.5)

        self.assertIn("Compressed context", memory._summary)

    def test_fallback_when_no_summarizer(self):
        """Works without summarizer (uses simple truncation)"""
        memory = ConversationMemory(summarizer_fn=None)

        for i in range(6):
            memory.add_turn(f"Question {i}", f"Answer {i}")

        # Wait for processing
        time.sleep(0.3)

        # Should still work, just with simple summarization
        context = memory.get_context()
        self.assertTrue(len(context) > 0)


class TestProductionUsage(unittest.TestCase):
    """Test patterns matching production usage in server.py"""

    def test_workflow_pattern(self):
        """Simulates the automatic workflow usage pattern"""
        memory = ConversationMemory()

        # Simulate 3 workflow iterations
        exchanges = [
            ("What's on my screen?", "I see VS Code with Python code."),
            ("Any errors?", "Yes, line 12 has a syntax error."),
            ("How do I fix it?", "Add a colon after the if statement."),
        ]

        for user, assistant in exchanges:
            # Get context before request (as done in _run_assistant_with_streaming_tts)
            context = memory.get_context()

            # After getting response, add to memory
            memory.add_turn(user, assistant)

        # Verify final state
        self.assertEqual(memory.turn_count, 3)
        final_context = memory.get_context()
        self.assertIn("syntax error", final_context)

    def test_context_available_immediately(self):
        """Context retrieval is instant (no blocking)"""
        memory = ConversationMemory()
        memory.add_turn("Test", "Response")

        start = time.perf_counter()
        for _ in range(100):
            memory.get_context()
        elapsed = time.perf_counter() - start

        # 100 context retrievals should be nearly instant
        self.assertLess(elapsed, 0.1)


if __name__ == "__main__":
    unittest.main()
