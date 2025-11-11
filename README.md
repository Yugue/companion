# AI Screen Companion

A minimal macOS screen capture library using ScreenCaptureKit for single-shot screenshots.

## Installation

```bash
python3 -m venv venv
source venv/bin/activate  # On macOS/Linux
pip install -r requirements.txt
```

## Usage

### Command Line

```bash
# Capture full screen with timestamp (saved to capture/captured/)
python scripts/grab_fullscreen_once.py

# Capture with specific dimensions (GPU downscale)
python scripts/grab_fullscreen_once.py --width 1365 --height 768

# Save to custom filename
python scripts/grab_fullscreen_once.py --output screenshot.png

# Save to custom directory with timestamp
python scripts/grab_fullscreen_once.py --save-dir /tmp/captures

# Capture without caching (useful for first-time captures)
python scripts/grab_fullscreen_once.py --no-cache

# Show timing information
python scripts/grab_fullscreen_once.py --show-timing
```

### Python API

```python
from capture.mac_screencap_once import capture_fullscreen_once

# Get PNG bytes
png_data = capture_fullscreen_once(
    width=1365,
    height=768,
    return_png=True,
    timeout_sec=3.0
)

# Save to timestamped file
filepath = capture_fullscreen_once(
    width=1365,
    height=768,
    save_to_file=True,
    capture_dir=Path("./screenshots")
)
print(f"Saved to: {filepath}")
```

## Permissions

This tool requires Screen Recording permission on macOS:

1. Open System Settings
2. Go to Privacy & Security → Screen Recording
3. Enable permission for Terminal (or your IDE)
4. Restart the application

## Features

- Single-shot screen capture (no continuous streaming)
- GPU-accelerated downscaling to target resolution
- Automatic timestamped file naming (millisecond precision)
- Returns PNG bytes or saves directly to file
- Clean resource management and teardown
- Clear permission error handling
- Minimal dependencies (PyObjC only)
- Organized capture storage in subdirectories
- **Optimized Performance**: 50-90ms capture time (57% faster than baseline)

## Performance

The implementation includes several performance optimizations:

- **Content Caching**: 5-second cache for display information saves ~40-50ms
- **Shared Resources**: Reused CIContext and dispatch queue
- **GPU Acceleration**: Hardware-based image processing
- **Typical capture times**: 
  - First capture: 85-90ms
  - Cached captures: 50-55ms
  - Large resolution (1920x1080): ~85ms

## Requirements

- macOS 12.3+
- Python 3.8+
- Screen Recording permission

