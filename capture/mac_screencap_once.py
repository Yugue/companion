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
from Foundation import NSObject, NSMutableData
import dispatch
from CoreMedia import CMSampleBufferGetImageBuffer
from Quartz.CoreVideo import kCVPixelFormatType_32BGRA
from Quartz.ImageIO import (
    CGImageDestinationCreateWithData,
    CGImageDestinationAddImage,
    CGImageDestinationFinalize,
    kCGImageDestinationLossyCompressionQuality,
)
from Quartz import CIImage, CIContext
from Quartz.CoreGraphics import (
    CGColorSpaceCreateDeviceRGB,
    kCGImageAlphaNoneSkipLast,
)
from UniformTypeIdentifiers import UTTypeJPEG
import ScreenCaptureKit

# Import PIL for WebP support
from PIL import Image

# Protocol
SCStreamOutput = objc.protocolNamed('SCStreamOutput')

# Thread-local storage for reusable buffers
_thread_local = threading.local()

def _get_thread_local_buffers():
    """Get thread-local buffers for image conversion"""
    if not hasattr(_thread_local, 'jpeg_buffer'):
        _thread_local.jpeg_buffer = NSMutableData.dataWithCapacity_(2 * 1024 * 1024)
        _thread_local.webp_buffer = io.BytesIO()
    else:
        _thread_local.jpeg_buffer.setLength_(0)
        _thread_local.webp_buffer.seek(0)
        _thread_local.webp_buffer.truncate(0)
    return _thread_local.jpeg_buffer, _thread_local.webp_buffer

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

def _optimized_cvpixelbuffer_to_webp(pixel_buffer) -> bytes:
    """Optimized CVPixelBuffer to WebP conversion using JPEG intermediate"""
    # Create CIImage from pixel buffer
    ci_image = CIImage.imageWithCVPixelBuffer_(pixel_buffer)
    if not ci_image:
        raise RuntimeError("Failed to create CIImage")
    
    # Use shared GPU context
    context = _get_ci_context()
    cg_image = context.createCGImage_fromRect_(ci_image, ci_image.extent())
    if not cg_image:
        raise RuntimeError("Failed to create CGImage")
    
    # Get thread-local buffers
    jpeg_buffer, webp_buffer = _get_thread_local_buffers()
    
    # Create JPEG with minimal compression for speed
    destination = CGImageDestinationCreateWithData(jpeg_buffer, UTTypeJPEG.identifier(), 1, None)
    if not destination:
        raise RuntimeError("Failed to create JPEG destination")
    
    # Use high quality for intermediate to preserve details
    properties = {
        kCGImageDestinationLossyCompressionQuality: 0.95
    }
    CGImageDestinationAddImage(destination, cg_image, properties)
    
    if not CGImageDestinationFinalize(destination):
        raise RuntimeError("Failed to finalize JPEG")
    
    # Convert JPEG to WebP using PIL
    jpeg_data = bytes(jpeg_buffer)
    pil_image = Image.open(io.BytesIO(jpeg_data))
    
    # Save as WebP with optimized settings
    # Quality 85 for good balance, method 4 for speed
    pil_image.save(webp_buffer, 'WEBP', quality=85, method=4)
    
    webp_buffer.seek(0)
    return webp_buffer.read()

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
    
    webp_data = _optimized_cvpixelbuffer_to_webp(pixel_buffer)
    
    # Save if requested
    if save_to_file:
        if capture_dir is None:
            capture_dir = Path(__file__).parent / "captured"
        capture_dir.mkdir(exist_ok=True)
        
        # Fast timestamp
        timestamp = f"{datetime.now():%Y%m%d_%H%M%S_%f}"[:-3]
        filepath = capture_dir / f"capture_{timestamp}.webp"
        filepath.write_bytes(webp_data)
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