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
# Capture full screen as PNG
python scripts/grab_fullscreen_once.py

# Capture with specific dimensions (GPU downscale)
python scripts/grab_fullscreen_once.py --width 1365 --height 768

# Get raw pixel buffer info
python scripts/grab_fullscreen_once.py --raw

# Custom output file
python scripts/grab_fullscreen_once.py --output screenshot.png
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

# Get raw pixel buffer
pixel_buffer = capture_fullscreen_once(
    return_png=False,
    timeout_sec=3.0
)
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
- Returns PNG bytes or raw CVPixelBuffer
- Clean resource management and teardown
- Clear permission error handling
- Minimal dependencies (PyObjC only)

## Requirements

- macOS 12.3+
- Python 3.8+
- Screen Recording permission

