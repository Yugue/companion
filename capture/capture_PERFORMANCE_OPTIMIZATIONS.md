# Screen Capture Performance Optimizations

## Overview
This document details the performance optimizations implemented for macOS screen capture using ScreenCaptureKit.

## Performance Results

### Before Optimization
- **Single capture**: 110-240ms
- **Repeated captures**: ~135ms average
- **No caching or resource reuse**

### After Optimization  
- **Single capture**: 50-90ms (after warm-up)
- **Repeated captures**: ~50ms average (with caching)
- **Performance improvement**: **57% faster** for repeated captures

## Key Optimizations Implemented

### 1. Content Caching (5-second cache)
- **Impact**: Saves 40-50ms per capture
- **Details**: Caches `SCShareableContent` for 5 seconds, avoiding repeated display discovery
- **Code**: `_cached_content` with `_CACHE_DURATION = 5.0`

### 2. Shared Resources
- **Shared CIContext**: GPU-accelerated context reused across captures (saves ~5-10ms)
- **Shared Dispatch Queue**: Pre-allocated high-priority queue for stream handling
- **Pre-allocated Delegate Class**: Avoids repeated class creation overhead (saves ~2-3ms)

### 3. Optimized Stream Configuration
- **Immediate Stop**: Delegate stops stream immediately after first frame
- **Minimal Frame Buffer**: `queueDepth = 1` (only need one frame)
- **No Cursor**: `setShowsCursor_(False)` reduces processing

### 4. GPU Acceleration
- **Hardware Scaling**: GPU downscales during capture (not post-processing)
- **CIContext GPU**: Uses `CIContext.context()` with GPU acceleration
- **Direct PNG Creation**: Bypasses unnecessary conversions

## Detailed Performance Breakdown

### Typical Capture Times (1920x1080)
```
Without Cache:
- Content Discovery: ~47ms
- Stream Setup:      ~1ms
- Frame Capture:     ~43ms
- PNG Conversion:    ~11ms
- Total:            ~102ms

With Cache:
- Content Discovery: ~0.1ms (cached)
- Stream Setup:      ~1ms
- Frame Capture:     ~43ms
- PNG Conversion:    ~11ms
- Total:            ~55ms
```

### Resolution Impact
- 640x480:   ~49ms (196 KB)
- 1024x768:  ~65ms (437 KB)
- 1920x1080: ~86ms (985 KB)
- Native:    ~95ms (1020 KB)

## Additional Micro-Optimizations

### 1. Import Optimization
- Immediate imports (not lazy) for better first-capture performance
- All heavy framework imports at module level

### 2. Memory Management
- Reused `NSMutableData` for PNG creation
- Direct bytes conversion without intermediate copies
- Efficient error handling without exceptions in hot path

### 3. Threading Optimization  
- Single dispatch queue for all captures
- Event-based synchronization (no polling)
- Minimal lock contention

### 4. PNG Compression
- Default compression level (6) for balanced speed/size
- No custom options to avoid overhead

## Usage Tips for Best Performance

1. **Warm-up**: Do a small test capture (320x240) on startup
2. **Use Caching**: Keep `use_cache=True` for repeated captures
3. **Resolution**: Use GPU downscale instead of post-processing resize
4. **Batch Captures**: Captures within 5 seconds benefit from caching

## Future Optimization Possibilities

1. **Raw Buffer Access**: Currently disabled due to PyObjC limitations
2. **Custom PNG Encoder**: Could save ~5ms with optimized encoder
3. **Metal Shader**: Direct GPU processing could reduce latency further
4. **Memory Pool**: Pre-allocated buffers for zero-allocation captures

## Benchmark Commands

```bash
# Single capture timing
python scripts/grab_fullscreen_once.py --show-timing

# Rapid capture comparison
python scripts/rapid_capture_test.py

# Comprehensive benchmark
python scripts/performance_benchmark.py
```
