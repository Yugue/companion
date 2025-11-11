# AI Screen Companion

A minimal macOS screen capture library using ScreenCaptureKit for single-shot screenshots.

## Installation

```bash
python3 -m venv venv
source venv/bin/activate  # On macOS/Linux
pip install -r requirements.txt
```

## Usage

### Interactive Server (Recommended)

```bash
# Start the interactive server with permission checking and performance monitoring
python server.py
```

The server provides:
- ✅ Automatic permission checking
- 📊 Performance monitoring and statistics
- 🚀 Optimized captures with warm-up
- 📸 Multiple resolution options:
  - Preset resolutions: VGA (640x480) to 4K (3840x2160)
  - Custom resolution input
  - Native fullscreen capture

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
- Returns HEIC bytes or saves directly to file (87-89% smaller than PNG)
- Clean resource management and teardown
- Clear permission error handling
- Minimal dependencies (PyObjC only)
- Organized capture storage in subdirectories
- **Ultra-Optimized Performance**: 70-90ms for Full HD captures
- **Resolution Scaling**: 45-50ms for 640x480, 140-160ms for 4K
- **50-60% faster than baseline implementation**

## Performance

The ultra-optimized implementation achieves exceptional performance:

### Capture Times by Resolution
- **640x480 (VGA)**: 45-50ms
- **1280x720 (HD)**: 60-65ms  
- **1920x1080 (Full HD)**: 70-90ms
- **2560x1440 (2K)**: 95-105ms
- **3840x2160 (4K)**: 140-160ms

### Key Optimizations
- **10-second content caching**: Reuses display information
- **Shared GPU context**: Single CIContext instance
- **Thread-local buffers**: 2MB pre-allocated PNG buffer
- **Optimized dispatch queue**: High-priority processing
- **Pre-allocated delegates**: Reduced PyObjC overhead
- **Immediate frame stop**: Prevents unnecessary processing

### Performance Characteristics
- **First capture**: ~120-150ms (cold start with imports)
- **Subsequent captures**: 70-90ms (warm cache)
- **Small resolutions**: Sub-50ms possible
- **Cache benefit**: 30-40% improvement

## Requirements

- macOS 12.3+
- Python 3.8+
- Screen Recording permission

