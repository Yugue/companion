# Conversation Memory System

The AI Screen Companion uses a sliding window + summarization approach for efficient conversation memory. This enables contextual conversations without unbounded token growth.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    CONVERSATION MEMORY                       │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Summary (~100 tokens)                              │   │
│  │  "User was debugging Python code, fixed import     │   │
│  │   error, then asked about VS Code shortcuts"       │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↑                                 │
│                    Async summarization                      │
│                    (background thread)                      │
│                           │                                 │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Recent Turns (last 3 exchanges, ~150 tokens)       │   │
│  │                                                     │   │
│  │  User: "How do I open the terminal?"               │   │
│  │  Assistant: "Press Cmd+backtick or go to View..."  │   │
│  │                                                     │   │
│  │  User: "What about split view?"                    │   │
│  │  Assistant: "Click the split icon in the top..."   │   │
│  │                                                     │   │
│  │  User: "Thanks, now how do I..."                   │   │
│  │  Assistant: [current response]                     │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## How It Works

### 1. Adding Turns
Each conversation exchange (user question + assistant response) is stored as a "turn":

```python
memory.add_turn(user_text="How do I save this file?",
                assistant_response="Press Cmd+S or go to File > Save.")
```

### 2. Sliding Window
Only the last 3 turns are kept verbatim. This ensures:
- Recent context is always available
- Token count stays bounded

### 3. Async Summarization
When turns exceed the threshold (5 by default):
1. A background thread is spawned
2. Older turns are summarized using Gemini
3. Summary replaces the old turns
4. **Zero latency impact** on the main workflow

### 4. Context Retrieval
When building prompts, memory provides formatted context:

```python
context = memory.get_context()
# Returns:
# [Previous context: User was working on Python code...]
# [Recent conversation:]
# User: How do I save?
# Assistant: Press Cmd+S...
```

## Token Budget

| Component | Tokens | Description |
|-----------|--------|-------------|
| Summary | ~100 | Compressed older context |
| Recent turns | ~150 | Last 3 exchanges verbatim |
| **Total overhead** | **~250** | Added to each request |

This is very efficient - roughly 250 tokens regardless of conversation length.

## Configuration

In `memory/conversation_memory.py`:

```python
MAX_RECENT_TURNS = 3      # Keep last N turns verbatim
SUMMARIZE_THRESHOLD = 5   # Trigger summarization when exceeded
MAX_SUMMARY_LENGTH = 200  # Max characters for summary
```

## Performance

### No Latency Impact
- Memory context retrieval is instant (simple string concatenation)
- Summarization runs in background thread
- Main workflow never waits for summarization

### Async Summarization Flow
```
Turn 5 added
    │
    ├──→ Main thread continues immediately
    │
    └──→ Background thread:
         1. Extract turns to summarize
         2. Call Gemini summarize_conversation()
         3. Update summary
         4. Trim old turns
```

## Usage Example

```python
from memory import ConversationMemory
from vision.gemini import summarize_conversation

# Initialize with Gemini summarizer
memory = ConversationMemory(summarizer_fn=summarize_conversation)

# Add turns as conversation progresses
memory.add_turn("What's on my screen?", "I see VS Code with a Python file...")
memory.add_turn("Any errors?", "Yes, line 42 has a syntax error...")

# Get context for next request
context = memory.get_context()

# Use in Gemini request
result = analyze_assistant_request(
    image_bytes=screenshot,
    user_text="How do I fix it?",
    memory_context=context  # Includes previous turns
)
```

## Files

- `memory/conversation_memory.py` - ConversationMemory class
- `memory/__init__.py` - Module exports
- `vision/gemini.py` - `summarize_conversation()` function

## Comparison with Other Approaches

| Approach | Pros | Cons | Used By |
|----------|------|------|---------|
| **Full History** | Complete context | Unbounded tokens | - |
| **Sliding Window** | Simple, bounded | Loses old context | Basic chatbots |
| **Summarization** | Bounded, retains context | Summarization cost | ChatGPT, Claude |
| **RAG/Vectors** | Long-term recall | Complex, latency | MemGPT |
| **Our Approach** | Bounded, async, fast | Summary quality | This project |

We use **Sliding Window + Async Summarization** - the best balance of simplicity, performance, and context retention for a real-time voice assistant.
