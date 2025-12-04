"""
Conversation Memory - Sliding window + summarization for AI assistant context.

Maintains conversation history efficiently:
- Recent turns kept verbatim (last N exchanges)
- Older turns compressed into rolling summary
- Async summarization to avoid blocking workflow
"""

import threading
import time
from typing import Optional, List, Tuple
from dataclasses import dataclass, field


@dataclass
class Turn:
    """Single conversation turn"""
    user: str
    assistant: str
    timestamp: float = field(default_factory=time.time)


class ConversationMemory:
    """
    Efficient conversation memory with sliding window + summarization.

    Token budget (approximate):
    - Summary: ~100 tokens (compressed older context)
    - Recent turns: ~150 tokens (last 3 exchanges)
    - Total overhead: ~250 tokens per request
    """

    # Configuration
    MAX_RECENT_TURNS = 3      # Keep last N turns verbatim
    SUMMARIZE_THRESHOLD = 5   # Summarize when turns exceed this
    MAX_SUMMARY_LENGTH = 200  # Max chars for summary

    def __init__(self, summarizer_fn: Optional[callable] = None):
        """
        Initialize conversation memory.

        Args:
            summarizer_fn: Async function(text) -> summary. If None, uses simple truncation.
        """
        self._turns: List[Turn] = []
        self._summary: str = ""
        self._summarizer_fn = summarizer_fn
        self._lock = threading.Lock()
        self._summarizing = False

    def add_turn(self, user_text: str, assistant_response: str):
        """
        Add a conversation turn and trigger async summarization if needed.

        Args:
            user_text: User's question/command
            assistant_response: Assistant's response
        """
        with self._lock:
            self._turns.append(Turn(user=user_text, assistant=assistant_response))

            # Trigger async summarization if we have too many turns
            if len(self._turns) >= self.SUMMARIZE_THRESHOLD and not self._summarizing:
                self._trigger_async_summarization()

    def get_context(self) -> str:
        """
        Get formatted context string for inclusion in prompts.

        Returns:
            Formatted string with summary + recent turns
        """
        with self._lock:
            parts = []

            # Add summary if exists
            if self._summary:
                parts.append(f"[Previous context: {self._summary}]")

            # Add recent turns
            recent = self._turns[-self.MAX_RECENT_TURNS:] if self._turns else []
            if recent:
                parts.append("[Recent conversation:]")
                for turn in recent:
                    parts.append(f"User: {turn.user}")
                    parts.append(f"Assistant: {turn.assistant}")

            return "\n".join(parts) if parts else ""

    def _trigger_async_summarization(self):
        """Trigger background summarization without blocking."""
        self._summarizing = True
        thread = threading.Thread(target=self._summarize_old_turns, daemon=True)
        thread.start()

    def _summarize_old_turns(self):
        """Summarize older turns in background thread."""
        try:
            with self._lock:
                if len(self._turns) < self.SUMMARIZE_THRESHOLD:
                    return

                # Get turns to summarize (all except recent ones)
                to_summarize = self._turns[:-self.MAX_RECENT_TURNS]
                keep_turns = self._turns[-self.MAX_RECENT_TURNS:]

            if not to_summarize:
                return

            # Build text to summarize
            old_context = self._summary + "\n" if self._summary else ""
            for turn in to_summarize:
                old_context += f"User asked: {turn.user}\n"
                old_context += f"Assistant said: {turn.assistant}\n"

            # Generate summary
            if self._summarizer_fn:
                try:
                    new_summary = self._summarizer_fn(old_context)
                    if new_summary:
                        new_summary = new_summary[:self.MAX_SUMMARY_LENGTH]
                except Exception:
                    # Fallback to simple truncation
                    new_summary = self._simple_summarize(old_context)
            else:
                new_summary = self._simple_summarize(old_context)

            # Update state
            with self._lock:
                self._summary = new_summary
                self._turns = keep_turns

        finally:
            self._summarizing = False

    def _simple_summarize(self, text: str) -> str:
        """Simple fallback summarization - extract key points."""
        # Take first and last portions to capture context
        if len(text) <= self.MAX_SUMMARY_LENGTH:
            return text.strip()

        half = self.MAX_SUMMARY_LENGTH // 2
        return (text[:half] + "..." + text[-half:]).strip()

    def clear(self):
        """Clear all memory."""
        with self._lock:
            self._turns = []
            self._summary = ""

    @property
    def turn_count(self) -> int:
        """Get total number of stored turns."""
        with self._lock:
            return len(self._turns)

    @property
    def has_context(self) -> bool:
        """Check if there's any context to include."""
        with self._lock:
            return bool(self._turns or self._summary)
