# Continuous Automatic Workflow

## Overview
The automatic workflow now runs **continuously** - always listening for voice input. When new voice is detected, it processes immediately and is ready for the next input.

## How It Works

```
┌─────────────────────────────────────────────┐
│  Background Voice Listener (Thread)         │
│  - Continuously listens to microphone        │
│  - Puts transcribed voice in queue           │
│  - Always running in background              │
└────────────┬────────────────────────────────┘
             │
             ▼ (when voice detected)
┌─────────────────────────────────────────────┐
│  Main Workflow Loop                         │
│  - Gets voice from queue                    │
│  - Captures screen                          │
│  - Analyzes with Gemini (with persona)      │
│  - Speaks response via voice-over           │
│  - Displays timing report                   │
│  - Waits for next voice input               │
└─────────────────────────────────────────────┘
```

## Architecture - Minimal & Simple

```python
# Background thread continuously listens
def voice_listener():
    while not stop_flag:
        transcript = capture_voice()  # Blocks until speech detected
        if transcript:
            voice_queue.put(transcript)

# Main thread processes voice inputs
while not stop_flag:
    try:
        voice = voice_queue.get(timeout=0.1)  # 100ms check
        # Process voice → capture → analyze → speak
    except queue.Empty:
        pass  # Keep listening
```

## Key Features

1. **Always Listening**: Background thread continuously monitors microphone
2. **Non-Blocking**: Main thread checks queue with 100ms timeout (responsive)
3. **Automatic Interruption**: New voice input immediately starts new workflow
4. **Simple Code**: ~70 lines, no complex state machines
5. **Clean Exit**: Ctrl+C stops everything gracefully

## Usage

```bash
# Start continuous workflow
python3 server.py
# Select "5" for automatic mode
# Proceed with [y]

# Now speak: "What do you see on my screen?"
# ✅ Assistant responds with persona
# 🎤 Still listening for next input

# Speak again: "How do I open Discord?"
# ✅ New workflow starts automatically
# 🎤 Still listening...

# Stop: Press Ctrl+C
```

## Behavior

### Scenario 1: Sequential Inputs (Normal)
```
[Start]
🎤 Listening...

User speaks: "What's on my screen?"
→ Capture screen
→ Analyze (with persona)
→ Speak response
→ Show timing
🎤 Listening again...

User speaks: "Open preferences"
→ Capture screen
→ Analyze (with persona)
→ Speak response
→ Show timing
🎤 Listening again...

[Ctrl+C]
✋ Stopping...
```

### Scenario 2: Voice While Processing (Interruption)
```
[Start]
🎤 Listening...

User speaks: "Long question..."
→ Capturing...
→ Analyzing... (5 seconds)

Meanwhile: User speaks again!
→ New voice in queue

Current workflow finishes
→ But on next loop iteration,
  new voice is already waiting!
→ Immediately starts new workflow
✅ No waiting, seamless switch
```

## Technical Details

### Voice Queue
- Thread-safe queue.Queue (built-in thread safety)
- Holds pending voice transcripts
- Main loop checks every 100ms

### Background Listener Thread
- Daemon thread (exits when main exits)
- Blocks on `workflow_voice_recognition()` until speech detected
- Puts result in queue
- Always running in background

### Main Workflow Loop
- Gets voice from queue (non-blocking with timeout)
- Processes: capture → analyze → speak
- Clears timing and repeats
- Responsive to Ctrl+C

### Interruption Mechanism
- **Implicit**: New voice arrives in queue while processing
- **Automatic**: Next loop iteration finds new voice waiting
- **No state tracking needed**: Simple queue check handles it

## Code Simplicity

The implementation is intentionally minimal:
- ~70 lines of actual logic (vs ~100+ before)
- No complex flags or state machines
- No threading complexity
- Queue.get() with timeout for responsiveness
- Single try/except for control flow

## Benefits

1. **Responsive**: Detects new voice while processing (100ms check)
2. **Simple**: Queue-based, no semaphores or locks
3. **Maintainable**: Clear flow, easy to follow
4. **Resilient**: Exception handling keeps loop running
5. **Efficient**: Only processes when voice present

## Limitations & Notes

1. **Voice buffer**: Multiple quick inputs may queue up
2. **No preview**: You don't see what's being processed until final report
3. **All or nothing**: Can't cancel mid-workflow (by design, simplified)
4. **Microphone exclusive**: Can't use microphone elsewhere while running

## Future Enhancements

If needed:
- Add audio indication when workflow starts
- Show processing progress in real-time
- Queue depth indicator (how many pending inputs)
- Keyboard shortcuts for manual control

But for now: **simple, clean, and it works** ✅
