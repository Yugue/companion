"""
Ultra-optimized screenshot capture for macOS using ScreenCaptureKit.
Maximizes performance through advanced caching and memory management.
Outputs WebP format for Gemini 2.5 Flash-Lite compatibility.
"""
import time
import threading
from typing import Optional, Union, Tuple
from pathlib import Path
from datetime import datetime
import io

# Core imports
import objc
from Foundation import NSObject
import dispatch
from CoreMedia import CMSampleBufferGetImageBuffer
from Quartz.CoreVideo import (
    kCVPixelFormatType_32BGRA,
    CVPixelBufferGetWidth,
    CVPixelBufferGetHeight,
    CVPixelBufferLockBaseAddress,
    CVPixelBufferUnlockBaseAddress,
    CVPixelBufferGetBytesPerRow,
    CVPixelBufferGetBaseAddress,
    kCVPixelBufferLock_ReadOnly
)
from Quartz import CIImage, CIContext
from Quartz.CoreGraphics import (
    CGColorSpaceCreateDeviceRGB,
    kCGImageAlphaNoneSkipLast
)
import ScreenCaptureKit

# Try to import optimized libraries, fall back to PIL if not available
try:
    import numpy as np
    import cv2
    _USE_OPTIMIZED = True
except ImportError as e:
    import warnings
    warnings.warn(f"numpy/cv2 not available ({e}), using slower PIL fallback. Install with: pip install numpy opencv-python")
    np = None
    cv2 = None
    _USE_OPTIMIZED = False

# Always import PIL as it's used in fallback
from PIL import Image

# Protocol
SCStreamOutput = objc.protocolNamed('SCStreamOutput')

# No longer need thread-local buffers since we removed JPEG intermediate

# Global cached resources
_ultra_cache = {
    'content': None,
    'content_time': 0,
    'display': None,
    'stream': None,
    'config': None,
    'filter': None,
    'queue': None,
    'delegate': None,
    'delegate_class': None,
}
_CACHE_DURATION = 10.0  # Extended cache duration

# Pre-create delegate class once
def _init_delegate_class():
    """Initialize delegate class once"""
    if _ultra_cache['delegate_class'] is None:
        class UltraCaptureDelegate(NSObject, protocols=[SCStreamOutput]):
            """Ultra-fast delegate with minimal overhead"""
            
            def init(self):
                self = objc.super(UltraCaptureDelegate, self).init()
                if self is None:
                    return None
                self.buffer = None
                self.event = threading.Event()
                return self
            
            def reset(self):
                """Reset for reuse"""
                self.buffer = None
                self.event.clear()
            
            def stream_didOutputSampleBuffer_ofType_(self, stream, sampleBuffer, outputType):
                """Minimal processing - just grab and signal"""
                if outputType == 0 and self.buffer is None:  # SCStreamOutputTypeScreen = 0
                    self.buffer = sampleBuffer
                    self.event.set()
                    # Immediate stop
                    stream.stopCaptureWithCompletionHandler_(None)
            
            def stream_didStopWithError_(self, stream, error):
                """Minimal stop handler"""
                self.event.set()
        
        _ultra_cache['delegate_class'] = UltraCaptureDelegate
    return _ultra_cache['delegate_class']

def _get_or_create_stream_resources(width: int, height: int) -> Tuple:
    """Get or create reusable stream resources"""
    current_time = time.time()
    
    # Check if we need to refresh content
    if (_ultra_cache['content'] is None or 
        current_time - _ultra_cache['content_time'] > _CACHE_DURATION):
        
        # Get fresh content
        event = threading.Event()
        result = [None, None]
        
        def handler(content, error):
            result[0] = content
            result[1] = error
            event.set()
        
        ScreenCaptureKit.SCShareableContent.getShareableContentWithCompletionHandler_(handler)
        
        if not event.wait(timeout=2.0):
            raise RuntimeError("Timeout getting content")
        
        if result[1]:
            raise PermissionError("Screen Recording permission required")
        
        _ultra_cache['content'] = result[0]
        _ultra_cache['content_time'] = current_time
        
        # Get primary display
        displays = _ultra_cache['content'].displays()
        if not displays:
            raise RuntimeError("No displays found")
        _ultra_cache['display'] = displays[0]
    
    # Create or reuse queue
    if _ultra_cache['queue'] is None:
        # High priority queue for maximum performance
        _ultra_cache['queue'] = dispatch.dispatch_queue_create(b"ultra.capture", None)
    
    # Create or update configuration
    display = _ultra_cache['display']
    if _ultra_cache['config'] is None:
        _ultra_cache['config'] = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
    
    config = _ultra_cache['config']
    config.setWidth_(width)
    config.setHeight_(height)
    config.setPixelFormat_(kCVPixelFormatType_32BGRA)
    config.setShowsCursor_(False)
    # Optimize for low latency
    # Note: setMinimumFrameInterval_ requires CMTime struct, skip for now
    # config.setQueueDepth_(1)  # Minimal buffering - may not be available
    
    # Create or reuse filter
    if _ultra_cache['filter'] is None:
        _ultra_cache['filter'] = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(
            display, []
        )
    
    # For now, always create a fresh stream until we can figure out how to update config
    # This is still fast due to cached content
    _ultra_cache['stream'] = ScreenCaptureKit.SCStream.alloc().initWithFilter_configuration_delegate_(
        _ultra_cache['filter'], config, None
    )
    
    # Create delegate if needed
    if _ultra_cache['delegate'] is None:
        DelegateClass = _init_delegate_class()
        _ultra_cache['delegate'] = DelegateClass.alloc().init()
    
    # Add output
    _ultra_cache['stream'].addStreamOutput_type_sampleHandlerQueue_error_(
        _ultra_cache['delegate'],
        ScreenCaptureKit.SCStreamOutputTypeScreen,
        _ultra_cache['queue'],
        None
    )
    
    return (
        _ultra_cache['stream'],
        _ultra_cache['delegate'],
        display.width() if width == display.width() else width,
        display.height() if height == display.height() else height
    )

# Global CIContext for reuse
_ci_context = None

def _get_ci_context():
    """Get or create shared CIContext"""
    global _ci_context
    if _ci_context is None:
        # Create GPU-accelerated context
        _ci_context = CIContext.context()
    return _ci_context

def _optimized_cvpixelbuffer_to_webp_cv2(pixel_buffer, quality: int = 85) -> bytes:
    """Ultra-fast direct CVPixelBuffer to WebP using OpenCV"""
    if not _USE_OPTIMIZED:
        return _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality)

    try:
        # Create CIImage from pixel buffer
        ci_image = CIImage.imageWithCVPixelBuffer_(pixel_buffer)
        if not ci_image:
            return _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality)

        # Use GPU context for fast conversion
        context = _get_ci_context()
        extent = ci_image.extent()
        width = int(extent.size.width)
        height = int(extent.size.height)

        # Create CGImage
        cg_image = context.createCGImage_fromRect_(ci_image, extent)
        if not cg_image:
            return _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality)

        # Direct CGImage to raw pixels
        from Quartz.CoreGraphics import (
            CGDataProviderCopyData,
            CGImageGetDataProvider,
            CGImageGetBytesPerRow
        )

        # Get raw pixel data
        data_provider = CGImageGetDataProvider(cg_image)
        pixel_data = CGDataProviderCopyData(data_provider)

        # Convert to numpy array directly
        import ctypes
        from Foundation import NSData

        ns_data = NSData.dataWithData_(pixel_data)
        bytes_per_row = CGImageGetBytesPerRow(cg_image)

        # Create numpy array directly from NSData bytes
        # NSData can be converted directly to bytes
        raw_data = bytes(ns_data)
        raw_array = np.frombuffer(raw_data, dtype=np.uint8)

        # Reshape considering row padding
        total_bytes = len(raw_array)
        expected_bytes = height * bytes_per_row

        # Handle size mismatch
        if total_bytes != expected_bytes:
            # Calculate actual dimensions from data
            actual_height = total_bytes // bytes_per_row
            if actual_height > 0:
                raw_array = raw_array[:actual_height * bytes_per_row]
                height = actual_height
            else:
                raise ValueError(f"Invalid data size: {total_bytes} bytes, expected {expected_bytes}")

        if bytes_per_row == width * 4:
            rgba_image = raw_array.reshape((height, width, 4))
        else:
            # Handle row padding
            padded = raw_array.reshape((height, bytes_per_row))
            rgba_image = padded[:, :width * 4].reshape((height, width, 4))

        # CoreGraphics provides RGBA format, OpenCV expects BGR
        # Convert RGBA to BGR: R->B, G->G, B->R, drop A
        bgr_image = rgba_image[:, :, [2, 1, 0]]  # Swap R and B channels

        # Direct encode to WebP with OpenCV
        encode_params = [cv2.IMWRITE_WEBP_QUALITY, quality]
        success, webp_data = cv2.imencode('.webp', bgr_image, encode_params)

        if not success:
            return _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality)

        return webp_data.tobytes()

    except Exception:
        return _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality)

def _direct_cgimage_to_webp(cg_image, width, height, quality: int = 85) -> bytes:
    """Direct CGImage to WebP conversion without JPEG intermediate"""
    # Use OpenCV if available for faster conversion
    if _USE_OPTIMIZED:
        from Quartz.CoreGraphics import (
            CGDataProviderCopyData,
            CGImageGetDataProvider,
            CGImageGetBytesPerRow
        )
        from Foundation import NSData
        import numpy as np

        # Get raw pixel data
        data_provider = CGImageGetDataProvider(cg_image)
        pixel_data = CGDataProviderCopyData(data_provider)
        ns_data = NSData.dataWithData_(pixel_data)
        raw_data = bytes(ns_data)
        raw_array = np.frombuffer(raw_data, dtype=np.uint8)

        # Handle row padding
        bytes_per_row = CGImageGetBytesPerRow(cg_image)
        total_bytes = len(raw_array)
        expected_bytes = height * bytes_per_row

        # Handle size mismatch
        if total_bytes != expected_bytes:
            actual_height = total_bytes // bytes_per_row
            if actual_height > 0:
                raw_array = raw_array[:actual_height * bytes_per_row]
                height = actual_height
            else:
                raise ValueError(f"Invalid data size: {total_bytes} bytes")

        if bytes_per_row == width * 4:
            rgba_image =raw_array.reshape((height, width, 4))
        else:
            padded = raw_array.reshape((height, bytes_per_row))
            rgba_image =padded[:, :width * 4].reshape((height, width, 4))

        # CoreGraphics actually provides RGBA format, OpenCV expects BGR
        # Convert RGBA to BGR: R->B, G->G, B->R, drop A
        bgr_image = rgba_image[:, :, [2, 1, 0]]  # Swap R and B channels

        # Direct WebP encoding with OpenCV
        encode_params = [cv2.IMWRITE_WEBP_QUALITY, quality]
        success, webp_data = cv2.imencode('.webp', bgr_image, encode_params)

        if success:
            return webp_data.tobytes()

    # Fallback to PIL
    from Quartz.CoreGraphics import (
        CGDataProviderCopyData,
        CGImageGetDataProvider,
        CGImageGetBytesPerRow
    )
    from Foundation import NSData
    import numpy as np

    data_provider = CGImageGetDataProvider(cg_image)
    pixel_data = CGDataProviderCopyData(data_provider)
    ns_data = NSData.dataWithData_(pixel_data)
    raw_data = bytes(ns_data)
    raw_array = np.frombuffer(raw_data, dtype=np.uint8)

    bytes_per_row = CGImageGetBytesPerRow(cg_image)
    total_bytes = len(raw_array)
    expected_bytes = height * bytes_per_row

    # Handle size mismatch
    if total_bytes != expected_bytes:
        actual_height = total_bytes // bytes_per_row
        if actual_height > 0:
            raw_array = raw_array[:actual_height * bytes_per_row]
            height = actual_height
        else:
            raise ValueError(f"Invalid data size: {total_bytes} bytes")

    if bytes_per_row == width * 4:
        rgba_image = raw_array.reshape((height, width, 4))
    else:
        padded = raw_array.reshape((height, bytes_per_row))
        rgba_image = padded[:, :width * 4].reshape((height, width, 4))

    # CoreGraphics provides RGBA format, PIL expects RGB
    # Just drop the alpha channel
    rgb_image = rgba_image[:, :, :3]  # Take R, G, B channels

    pil_image = Image.fromarray(rgb_image, mode='RGB')
    webp_buffer = io.BytesIO()
    pil_image.save(webp_buffer, 'WEBP', quality=quality, method=0)

    webp_buffer.seek(0)
    return webp_buffer.read()

def _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality: int = 85) -> bytes:
    """Direct CVPixelBuffer to WebP conversion without JPEG intermediate"""
    # Create CIImage from pixel buffer
    ci_image = CIImage.imageWithCVPixelBuffer_(pixel_buffer)
    if not ci_image:
        raise RuntimeError("Failed to create CIImage")

    # Use shared GPU context
    context = _get_ci_context()
    extent = ci_image.extent()
    cg_image = context.createCGImage_fromRect_(ci_image, extent)
    if not cg_image:
        raise RuntimeError("Failed to create CGImage")

    # Get dimensions
    width = int(extent.size.width)
    height = int(extent.size.height)

    # Direct conversion without JPEG intermediate
    return _direct_cgimage_to_webp(cg_image, width, height, quality)

def _optimized_cvpixelbuffer_to_webp(pixel_buffer, quality: int = 85) -> bytes:
    """Choose best available WebP conversion method"""
    if _USE_OPTIMIZED:
        # Use OpenCV for fastest conversion
        return _optimized_cvpixelbuffer_to_webp_cv2(pixel_buffer, quality)
    else:
        # Use PIL method without JPEG intermediate
        return _optimized_cvpixelbuffer_to_webp_pil(pixel_buffer, quality)

def generate_capture_filename(base_dir: Optional[Path] = None) -> Path:
    """Generate a timestamped filename for captures."""
    if base_dir is None:
        base_dir = Path(__file__).parent / "captured"

    # Ensure directory exists
    base_dir.mkdir(exist_ok=True)

    # Fast timestamp generation
    timestamp = f"{datetime.now():%Y%m%d_%H%M%S_%f}"[:-3]
    filename = f"capture_{timestamp}.webp"

    return base_dir / filename

def save_webp_to_file(webp_data: bytes, capture_dir: Optional[Path] = None) -> Path:
    """
    Save WebP data to a timestamped file.

    Args:
        webp_data: WebP image data
        capture_dir: Directory to save captures (default: capture/captured/)

    Returns:
        Path to saved file
    """
    filepath = generate_capture_filename(capture_dir)
    filepath.write_bytes(webp_data)
    return filepath


def cleanup_old_captures(capture_dir: Optional[Path] = None, keep_count: int = 10) -> int:
    """
    Remove old captures, keeping only the most recent ones.

    Args:
        capture_dir: Directory containing captures (default: capture/captured/)
        keep_count: Number of recent captures to keep

    Returns:
        Number of files deleted
    """
    if capture_dir is None:
        capture_dir = Path(__file__).parent / "captured"

    if not capture_dir.exists():
        return 0

    # Get all webp files sorted by modification time (oldest first)
    captures = sorted(capture_dir.glob("*.webp"), key=lambda p: p.stat().st_mtime)

    # Calculate how many to delete
    delete_count = max(0, len(captures) - keep_count)
    if delete_count == 0:
        return 0

    # Delete oldest files
    deleted = 0
    for filepath in captures[:delete_count]:
        try:
            filepath.unlink()
            deleted += 1
        except Exception:
            pass  # Skip files that can't be deleted

    return deleted

def capture_fullscreen_once(
    width: Optional[int] = None,
    height: Optional[int] = None,
    return_png: bool = True,
    timeout_sec: float = 3.0,
    save_to_file: bool = False,
    capture_dir: Optional[Path] = None,
    use_cache: bool = True
) -> Optional[Union[bytes, memoryview, Path]]:
    """
    Ultra-optimized screen capture with WebP output.
    
    Args:
        width: Target width for GPU downscale (None = native resolution)
        height: Target height for GPU downscale (None = native resolution)
        return_png: If True, return WebP bytes. Otherwise raise NotImplementedError
        timeout_sec: Maximum time to wait for capture
        save_to_file: If True, save to timestamped file and return Path
        capture_dir: Directory to save captures (default: capture/captured/)
        use_cache: Ignored - ultra implementation always uses optimal caching
    
    Returns:
        WebP bytes, Path to saved file, or None on failure
        
    Raises:
        PermissionError: If Screen Recording permission is not granted
        RuntimeError: If capture fails for other reasons
        NotImplementedError: If return_png is False
    """
    if not return_png and not save_to_file:
        raise NotImplementedError(
            "Raw pixel buffer access is not supported due to PyObjC limitations. "
            "Please use return_png=True to get WebP data instead."
        )
    
    # Get display dimensions if needed
    if width is None or height is None:
        if _ultra_cache['display']:
            display = _ultra_cache['display']
        else:
            # Quick content fetch
            content = ScreenCaptureKit.SCShareableContent.alloc().init()
            displays = content.displays()
            if not displays:
                raise RuntimeError("No displays")
            display = displays[0]
        width = width or display.width()
        height = height or display.height()
    
    # Get or create stream resources
    stream, delegate, actual_width, actual_height = _get_or_create_stream_resources(width, height)
    
    # Reset delegate for reuse
    delegate.reset()
    
    # Start capture with minimal overhead
    start_event = threading.Event()
    start_error = [None]
    
    def start_handler(error):
        start_error[0] = error
        start_event.set()
    
    stream.startCaptureWithCompletionHandler_(start_handler)
    
    if not start_event.wait(timeout=1.0):
        raise RuntimeError("Start timeout")
    
    if start_error[0]:
        raise PermissionError("Screen Recording permission required")
    
    # Wait for frame
    if not delegate.event.wait(timeout=timeout_sec):
        stream.stopCaptureWithCompletionHandler_(None)
        raise RuntimeError("Capture timeout")
    
    if not delegate.buffer:
        raise RuntimeError("No frame captured")
    
    # Convert to WebP with maximum speed
    pixel_buffer = CMSampleBufferGetImageBuffer(delegate.buffer)
    if not pixel_buffer:
        raise RuntimeError("No pixel buffer")
    
    # Use optimized conversion with quality parameter
    webp_data = _optimized_cvpixelbuffer_to_webp(pixel_buffer, quality=85)

    # Save if requested (using separate function)
    if save_to_file:
        filepath = save_webp_to_file(webp_data, capture_dir)
        return filepath

    return webp_data

# Pre-warm function for maximum first-capture speed
def prewarm_capture_system():
    """Pre-initialize all capture resources for instant first capture"""
    try:
        # Force initialization of all cached resources
        _get_or_create_stream_resources(320, 240)
        # Do a test capture to ensure everything is ready
        capture_fullscreen_once(320, 240, timeout_sec=1.0)
    except:
        pass  # Ignore errors during pre-warm


class BackgroundCaptureLoop:
    """
    Background capture loop that maintains a "last screen" snapshot.

    Runs a low-rate capture loop in the background, keeping the latest
    WebP screenshot in memory (already encoded, sized correctly).

    When user finishes speaking, reuse the last screenshot instead of
    re-capturing - saves ~100-300ms on the hot path.
    """

    def __init__(self, width: int = 1366, height: int = 768, interval_ms: int = 300):
        """
        Initialize background capture loop.

        Args:
            width: Capture width
            height: Capture height
            interval_ms: Capture interval in milliseconds (default 300ms)
        """
        self.width = width
        self.height = height
        self.interval_sec = interval_ms / 1000.0

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Latest captured data
        self._last_webp: Optional[bytes] = None
        self._last_capture_time: float = 0

    def start(self):
        """Start the background capture loop."""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the background capture loop."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
            self._thread = None

    def _capture_loop(self):
        """Internal capture loop running in background thread."""
        while self._running:
            try:
                # Capture screenshot
                webp_data = capture_fullscreen_once(
                    width=self.width,
                    height=self.height,
                    save_to_file=False,
                    timeout_sec=1.0
                )

                if webp_data:
                    with self._lock:
                        self._last_webp = webp_data
                        self._last_capture_time = time.time()

            except Exception:
                # Silently ignore capture errors in background
                pass

            # Sleep for the interval
            time.sleep(self.interval_sec)

    def get_latest(self) -> Tuple[Optional[bytes], float]:
        """
        Get the latest captured screenshot.

        Returns:
            Tuple of (webp_bytes, capture_timestamp) or (None, 0) if no capture available
        """
        with self._lock:
            return self._last_webp, self._last_capture_time

    def get_latest_if_fresh(self, max_age_ms: int = 500) -> Optional[bytes]:
        """
        Get the latest screenshot if it's fresh enough.

        Args:
            max_age_ms: Maximum age in milliseconds for a screenshot to be considered fresh

        Returns:
            WebP bytes if fresh, None otherwise
        """
        with self._lock:
            if self._last_webp is None:
                return None

            age_ms = (time.time() - self._last_capture_time) * 1000
            if age_ms <= max_age_ms:
                return self._last_webp
            return None

    def is_running(self) -> bool:
        """Check if the capture loop is running."""
        return self._running

    @property
    def last_capture_age_ms(self) -> float:
        """Get the age of the last capture in milliseconds."""
        with self._lock:
            if self._last_capture_time == 0:
                return float('inf')
            return (time.time() - self._last_capture_time) * 1000