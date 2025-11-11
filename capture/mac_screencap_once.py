"""
Optimized screenshot capture for macOS using ScreenCaptureKit.
Captures a single frame from the primary display and returns PNG bytes or saves to file.
"""
import time
import threading
from typing import Optional, Union
from pathlib import Path
from datetime import datetime

# Core imports - loaded immediately for performance
import objc
from Foundation import NSObject, NSMutableData
import dispatch
from CoreMedia import CMSampleBufferGetImageBuffer
from Quartz.CoreVideo import (
    CVPixelBufferLockBaseAddress,
    CVPixelBufferUnlockBaseAddress,
    CVPixelBufferGetBaseAddress,
    CVPixelBufferGetBytesPerRow,
    CVPixelBufferGetHeight,
    kCVPixelBufferLock_ReadOnly,
    kCVPixelFormatType_32BGRA,
)
from Quartz.ImageIO import (
    CGImageDestinationCreateWithData,
    CGImageDestinationAddImage,
    CGImageDestinationFinalize,
)
from UniformTypeIdentifiers import UTTypePNG
from Quartz import CIImage, CIContext
import ScreenCaptureKit

# Protocol
SCStreamOutput = objc.protocolNamed('SCStreamOutput')

# Performance optimizations: Shared resources
_shared_context = None
_shared_queue = None
_delegate_class = None

def _get_shared_context():
    """Get shared CIContext for faster PNG conversion"""
    global _shared_context
    if _shared_context is None:
        # Create with default GPU acceleration
        _shared_context = CIContext.context()
    return _shared_context

def _get_shared_queue():
    """Get shared dispatch queue for stream handling"""
    global _shared_queue
    if _shared_queue is None:
        # Create high priority queue
        _shared_queue = dispatch.dispatch_queue_create(b"screencapture.queue", None)
    return _shared_queue

# Content caching for performance
_cached_content = None
_cache_time = 0
_CACHE_DURATION = 5.0

# Pre-allocated delegate class for reuse
def _get_delegate_class():
    """Get or create optimized delegate class"""
    global _delegate_class
    if _delegate_class is None:
        class ScreenCaptureDelegate(NSObject, protocols=[SCStreamOutput]):
            """Optimized delegate for fast capture"""
            
            def init(self):
                self = objc.super(ScreenCaptureDelegate, self).init()
                if self is None:
                    return None
                self.captured_buffer = None
                self.capture_complete = threading.Event()
                self.frame_count = 0
                return self
            
            def stream_didOutputSampleBuffer_ofType_(self, stream, sampleBuffer, outputType):
                """Capture first frame and stop immediately"""
                self.frame_count += 1
                if outputType == ScreenCaptureKit.SCStreamOutputTypeScreen and self.captured_buffer is None:
                    self.captured_buffer = sampleBuffer
                    self.capture_complete.set()
                    # Stop stream immediately
                    stream.stopCaptureWithCompletionHandler_(lambda error: None)
            
            def stream_didStopWithError_(self, stream, error):
                """Handle stream stop"""
                self.capture_complete.set()
        
        _delegate_class = ScreenCaptureDelegate
    return _delegate_class


def generate_capture_filename(base_dir: Optional[Path] = None) -> Path:
    """Generate a timestamped filename for captures."""
    if base_dir is None:
        base_dir = Path(__file__).parent / "captured"
    
    # Ensure directory exists
    base_dir.mkdir(exist_ok=True)
    
    # Generate timestamp with milliseconds
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # Remove last 3 digits to get milliseconds
    filename = f"capture_{timestamp}.png"
    
    return base_dir / filename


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
    Capture a single screenshot of the primary display.
    
    Args:
        width: Target width for GPU downscale (None = native resolution)
        height: Target height for GPU downscale (None = native resolution)
        return_png: If True, return PNG bytes. Otherwise raise NotImplementedError
        timeout_sec: Maximum time to wait for capture
        save_to_file: If True, save to timestamped file and return Path
        capture_dir: Directory to save captures (default: capture/captured/)
        use_cache: Use cached shareable content for better performance
    
    Returns:
        PNG bytes, Path to saved file, or None on failure
        
    Raises:
        PermissionError: If Screen Recording permission is not granted
        RuntimeError: If capture fails for other reasons
        NotImplementedError: If return_png is False (raw buffer not supported due to PyObjC limitations)
    """
    if not return_png and not save_to_file:
        raise NotImplementedError(
            "Raw pixel buffer access is not supported due to PyObjC limitations. "
            "Please use return_png=True to get PNG data instead."
        )
    
    # Step 1: Get shareable content (with caching)
    global _cached_content, _cache_time
    
    # Check cache first
    current_time = time.time()
    if use_cache and _cached_content and (current_time - _cache_time) < _CACHE_DURATION:
        shareable_content = _cached_content
    else:
        # Get fresh content
        content_ready = threading.Event()
        content_result = [None, None]  # [content, error]
        
        def content_handler(content, error):
            content_result[0] = content
            content_result[1] = error
            content_ready.set()
        
        ScreenCaptureKit.SCShareableContent.getShareableContentWithCompletionHandler_(content_handler)
        
        if not content_ready.wait(timeout=timeout_sec):
            raise RuntimeError("Timeout waiting for shareable content")
        
        if content_result[1]:
            error_desc = str(content_result[1].localizedDescription())
            if "declined TCCs" in error_desc or "denied" in error_desc:
                raise PermissionError(
                    "Screen Recording permission required. "
                    "Grant permission in System Settings → Privacy & Security → Screen Recording"
                )
            raise RuntimeError(f"Failed to get shareable content: {content_result[1]}")
        
        shareable_content = content_result[0]
        
        # Update cache
        _cached_content = shareable_content
        _cache_time = current_time
    
    displays = shareable_content.displays()
    if not displays:
        raise RuntimeError("No displays found")
    
    # Use the primary display (first in list)
    primary_display = displays[0]
    
    # Step 2: Setup stream
    # Create filter
    content_filter = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(
        primary_display, []
    )
    
    # Configure stream
    config = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
    config.setWidth_(width or primary_display.width())
    config.setHeight_(height or primary_display.height())
    config.setPixelFormat_(kCVPixelFormatType_32BGRA)
    config.setShowsCursor_(False)
    
    # Performance settings (commented out due to PyObjC issues)
    # config.setMinimumFrameInterval_(1.0/60.0)  # 60 FPS max
    # config.setQueueDepth_(1)  # Only need one frame
    
    # Create stream
    stream = ScreenCaptureKit.SCStream.alloc().initWithFilter_configuration_delegate_(
        content_filter, config, None
    )
    
    # Create and set delegate (reuse class)
    DelegateClass = _get_delegate_class()
    delegate = DelegateClass.alloc().init()
    
    # Use shared high-priority queue
    queue = _get_shared_queue()
    stream.addStreamOutput_type_sampleHandlerQueue_error_(
        delegate,
        ScreenCaptureKit.SCStreamOutputTypeScreen,
        queue,
        None
    )
    
    # Step 3: Start capture
    start_ready = threading.Event()
    start_error = [None]
    
    def start_handler(error):
        start_error[0] = error
        start_ready.set()
    
    stream.startCaptureWithCompletionHandler_(start_handler)
    
    if not start_ready.wait(timeout=timeout_sec):
        raise RuntimeError("Timeout waiting for capture to start")
    
    if start_error[0]:
        error_desc = str(start_error[0].localizedDescription())
        if "not have permission" in error_desc or "Screen Recording" in error_desc:
            raise PermissionError(
                "Screen Recording permission required. "
                "Grant permission in System Settings → Privacy & Security → Screen Recording"
            )
        raise RuntimeError(f"Failed to start capture: {start_error[0]}")
    
    # Wait for frame
    if not delegate.capture_complete.wait(timeout=timeout_sec):
        stream.stopCaptureWithCompletionHandler_(None)
        if delegate.frame_count == 0:
            raise PermissionError(
                "No frames received - likely missing Screen Recording permission. "
                "Grant permission in System Settings → Privacy & Security → Screen Recording"
            )
        else:
            raise RuntimeError(f"Capture incomplete - received {delegate.frame_count} frames but didn't complete")
    
    if not delegate.captured_buffer:
        raise RuntimeError("No frame captured")
    
    # Step 4: Convert to PNG
    pixel_buffer = CMSampleBufferGetImageBuffer(delegate.captured_buffer)
    if not pixel_buffer:
        raise RuntimeError("Failed to get pixel buffer from sample")
    
    # Use shared GPU-accelerated context
    ci_image = CIImage.imageWithCVPixelBuffer_(pixel_buffer)
    if not ci_image:
        raise RuntimeError("Failed to create CIImage from CVPixelBuffer")
    
    context = _get_shared_context()
    cg_image = context.createCGImage_fromRect_(ci_image, ci_image.extent())
    if not cg_image:
        raise RuntimeError("Failed to create CGImage from CIImage")
    
    # Create PNG data with optimized settings
    data = NSMutableData.data()
    destination = CGImageDestinationCreateWithData(data, UTTypePNG.identifier(), 1, None)
    if not destination:
        raise RuntimeError("Failed to create image destination")
    
    # Add image with default compression
    CGImageDestinationAddImage(destination, cg_image, None)
    if not CGImageDestinationFinalize(destination):
        raise RuntimeError("Failed to finalize image destination")
    
    png_data = bytes(data)
    
    # Step 5: Save or return
    if save_to_file:
        filepath = generate_capture_filename(capture_dir)
        filepath.write_bytes(png_data)
        return filepath
    else:
        return png_data
