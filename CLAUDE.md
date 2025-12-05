# Claude Code Instructions

## Project Overview

AI Screen Companion - A real-time voice-controlled screen assistant for macOS. Users speak to the assistant, it captures the screen, analyzes it with Gemini AI, and responds with voice synthesis.

## Architecture

```
companion/
├── server.py              # Main entry point, WorkflowServer class
├── config.py              # All configuration settings
├── capture/               # Screen capture (ScreenCaptureKit)
│   └── mac_screencap_once.py
├── vision/                # Gemini AI integration
│   └── gemini.py
├── voice_recognition/     # Whisper-based speech-to-text
│   └── voice_stream_realtime.py
├── voice_over/            # Piper TTS synthesis
├── memory/                # Conversation memory system
│   └── conversation_memory.py
├── tests/                 # Unit tests (unittest)
└── docs/                  # Documentation
```

## Key Workflows

### Automatic Workflow (mode_automatic in server.py)
1. Background capture loop runs during voice input
2. User speaks → voice recognition transcribes
3. Cached screenshot is used (saves ~100-300ms)
4. Gemini analyzes screen + question with conversation memory
5. Streaming TTS speaks response as sentences arrive

### Memory System
- Sliding window: keeps last 3 turns verbatim
- Async summarization: older turns compressed in background
- Zero latency impact on main workflow
- See `docs/MEMORY.md` for details

## Code Conventions

### Style
- Minimalistic, clean code
- No over-engineering - only add what's needed
- Prefer editing existing files over creating new ones
- Keep functions focused and small

### Error Handling
- Silent failures for non-critical paths (background tasks)
- User-facing errors should be clear but brief
- Use `try/except` sparingly, only where needed

### Configuration
- All settings in `config.py`
- Use `getattr(config, 'SETTING', default)` for optional settings
- Document settings with comments

### Threading
- Background tasks use daemon threads
- Use `threading.Lock()` for shared state
- Queue-based communication between threads

## Running the Project

```bash
# Main server
python3 server.py

# Run tests
python3 -m unittest discover tests -v

# Run specific test module
python3 -m unittest tests.memory.test_conversation_memory -v
```

## Key Dependencies

- `google-generativeai` - Gemini API
- `pywhispercpp` - Speech recognition (Metal accelerated)
- `pyaudio` - Audio input
- `piper` - TTS synthesis (external binary)
- `pyobjc` - macOS ScreenCaptureKit bindings

## Important Patterns

### Streaming TTS with Gemini
```python
def on_sentence(sentence: str):
    tts_queue.put(sentence)

result = analyze_assistant_request(
    image_bytes=webp,
    user_text=transcript,
    on_sentence=on_sentence,  # Called for each complete sentence
    memory_context=memory.get_context()
)
```

### Background Capture Loop
```python
self.background_capture = BackgroundCaptureLoop(
    width=config.DEFAULT_CAPTURE_WIDTH,
    height=config.DEFAULT_CAPTURE_HEIGHT,
    interval_ms=300
)
self.background_capture.start()
# ... voice recognition runs ...
webp = self.background_capture.get_latest_if_fresh(max_age_ms=500)
```

### Conversation Memory
```python
# Get context (instant, non-blocking)
context = self.memory.get_context()

# Add turn after response (triggers async summarization if needed)
self.memory.add_turn(user_text, assistant_response)
```

## Testing Guidelines

- Tests go in `tests/<module>/test_<name>.py`
- Use `unittest` (not pytest)
- Mock external services (Gemini API)
- Test production usage patterns
- Keep tests minimal and focused

## Performance Priorities

1. **Latency** - Minimize time from user speech end to first audio response
2. **Memory** - Bounded token usage via sliding window + summarization
3. **Reliability** - Graceful fallbacks, async operations don't block

## Common Tasks

### Adding a new config option
1. Add to `config.py` with comment
2. Use `getattr(config, 'OPTION', default)` in code

### Modifying Gemini behavior
1. Update prompts in `config.py` (ASSISTANT_SYSTEM_PROMPT, ASSISTANT_FEWSHOT_BLOCK)
2. Adjust generation config (ASSISTANT_GENERATION_CONFIG)

### Adding memory features
1. Modify `memory/conversation_memory.py`
2. Add tests in `tests/memory/`
3. Update `docs/MEMORY.md`
