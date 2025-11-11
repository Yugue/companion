"""
Minimal on-demand screenshot capture for macOS using ScreenCaptureKit.
Captures a single frame from the primary display and returns PNG bytes or CVPixelBuffer.
"""
import time
import threading
import ctypes
from typing import Optional, Union

import objc
from Foundation import (
    NSObject,
    NSRunLoop,
    NSDefaultRunLoopMode,
    NSDate,
)
import dispatch
from Quartz.CoreGraphics import (
    CGImageGetWidth,
    CGImageGetHeight,
    CGImageGetBytesPerRow,
)
from CoreMedia import (
    CMSampleBufferGetImageBuffer,
)
from Quartz.CoreVideo import (
    CVPixelBufferLockBaseAddress,
    CVPixelBufferUnlockBaseAddress,
    CVPixelBufferGetBaseAddress,
    CVPixelBufferGetBytesPerRow,
    CVPixelBufferGetWidth,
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
import ScreenCaptureKit

# Define the protocols
SCStreamOutput = objc.protocolNamed('SCStreamOutput')


class ScreenCaptureDelegate(NSObject, protocols=[SCStreamOutput]):
    """Delegate to receive CMSampleBuffer from SCStream."""
    
    def init(self):
        self = objc.super(ScreenCaptureDelegate, self).init()
        if self is None:
            return None
        self.captured_buffer = None
        self.capture_complete = threading.Event()
        self.error = None
        return self
    
    def stream_didOutputSampleBuffer_ofType_(self, stream, sampleBuffer, outputType):
        """Called when a new frame is available."""
        if outputType == ScreenCaptureKit.SCStreamOutputTypeScreen and self.captured_buffer is None:
            # Store the first video frame
            self.captured_buffer = sampleBuffer
            self.capture_complete.set()
            # Stop the stream
            stream.stopCaptureWithCompletionHandler_(None)
    
    def stream_didStopWithError_(self, stream, error):
        """Called when stream stops."""
        if error:
            self.error = error
        self.capture_complete.set()


def _convert_pixelbuffer_to_png(pixel_buffer) -> bytes:
    """Convert CVPixelBuffer to PNG bytes using CoreImage/ImageIO."""
    from Quartz.CoreImage import CIImage, CIContext
    from Foundation import NSMutableData
    
    # Create CIImage from pixel buffer
    ci_image = CIImage.imageWithCVPixelBuffer_(pixel_buffer)
    if not ci_image:
        raise RuntimeError("Failed to create CIImage from CVPixelBuffer")
    
    # Create context and render to CGImage
    context = CIContext.context()
    cg_image = context.createCGImage_fromRect_(ci_image, ci_image.extent())
    if not cg_image:
        raise RuntimeError("Failed to create CGImage from CIImage")
    
    # Create PNG data
    data = NSMutableData.data()
    destination = CGImageDestinationCreateWithData(data, UTTypePNG.identifier(), 1, None)
    if not destination:
        raise RuntimeError("Failed to create image destination")
    
    # Add image and finalize
    CGImageDestinationAddImage(destination, cg_image, None)
    if not CGImageDestinationFinalize(destination):
        raise RuntimeError("Failed to finalize image destination")
    
    # Convert NSData to bytes
    return bytes(data)


def capture_fullscreen_once(
    width: Optional[int] = None,
    height: Optional[int] = None,
    return_png: bool = True,
    timeout_sec: float = 3.0
) -> Optional[Union[bytes, memoryview]]:
    """
    Capture a single screenshot of the primary display.
    
    Args:
        width: Target width for GPU downscale (None = native resolution)
        height: Target height for GPU downscale (None = native resolution)
        return_png: If True, return PNG bytes. Otherwise return CVPixelBuffer memoryview
        timeout_sec: Maximum time to wait for capture
    
    Returns:
        PNG bytes or CVPixelBuffer memoryview, or None on failure
        
    Raises:
        PermissionError: If Screen Recording permission is not granted
        RuntimeError: If capture fails for other reasons
    """
    # Get shareable content
    shareable_content = None
    content_error = None
    content_ready = threading.Event()
    
    def content_handler(content, error):
        nonlocal shareable_content, content_error
        shareable_content = content
        content_error = error
        content_ready.set()
    
    ScreenCaptureKit.SCShareableContent.getShareableContentWithCompletionHandler_(content_handler)
    
    # Wait for content discovery
    if not content_ready.wait(timeout=timeout_sec):
        raise RuntimeError("Timeout waiting for shareable content")
    
    if content_error:
        error_desc = str(content_error.localizedDescription())
        if "declined TCCs" in error_desc or "denied" in error_desc:
            raise PermissionError(
                "Screen Recording permission required. "
                "Grant permission in System Settings → Privacy & Security → Screen Recording"
            )
        raise RuntimeError(f"Failed to get shareable content: {content_error}")
    
    displays = shareable_content.displays()
    if not displays:
        raise RuntimeError("No displays found")
    
    # Use the primary display (first in list)
    primary_display = displays[0]
    
    # Create content filter
    content_filter = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(
        primary_display, []
    )
    
    # Configure stream
    config = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
    
    # Set resolution
    if width and height:
        config.setWidth_(width)
        config.setHeight_(height)
    else:
        # Use native resolution
        config.setWidth_(primary_display.width())
        config.setHeight_(primary_display.height())
    
    # Configure for single frame capture
    config.setPixelFormat_(kCVPixelFormatType_32BGRA)
    config.setShowsCursor_(False)
    # Skip interval and queue depth settings for now to avoid potential issues
    
    # Create stream
    stream = ScreenCaptureKit.SCStream.alloc().initWithFilter_configuration_delegate_(
        content_filter, config, None
    )
    
    # Create and set delegate
    delegate = ScreenCaptureDelegate.alloc().init()
    
    # Add stream output (use main queue for simplicity)
    stream.addStreamOutput_type_sampleHandlerQueue_error_(
        delegate,
        ScreenCaptureKit.SCStreamOutputTypeScreen,
        dispatch.dispatch_get_main_queue(),
        None
    )
    
    # Start capture
    capture_started = threading.Event()
    start_error = None
    
    def start_handler(error):
        nonlocal start_error
        start_error = error
        capture_started.set()
    
    stream.startCaptureWithCompletionHandler_(start_handler)
    
    if not capture_started.wait(timeout=timeout_sec):
        raise RuntimeError("Timeout waiting for capture to start")
    
    if start_error:
        # Check if it's a permission error
        error_desc = str(start_error.localizedDescription())
        if "not have permission" in error_desc or "Screen Recording" in error_desc:
            raise PermissionError(
                "Screen Recording permission required. "
                "Grant permission in System Settings → Privacy & Security → Screen Recording"
            )
        raise RuntimeError(f"Failed to start capture: {start_error}")
    
    # Wait for frame capture
    if not delegate.capture_complete.wait(timeout=timeout_sec):
        stream.stopCaptureWithCompletionHandler_(None)
        raise PermissionError(
            "No frames received - likely missing Screen Recording permission. "
            "Grant permission in System Settings → Privacy & Security → Screen Recording"
        )
    
    if delegate.error:
        raise RuntimeError(f"Capture failed: {delegate.error}")
    
    if not delegate.captured_buffer:
        raise RuntimeError("No frame captured")
    
    # Extract CVPixelBuffer
    pixel_buffer = CMSampleBufferGetImageBuffer(delegate.captured_buffer)
    if not pixel_buffer:
        raise RuntimeError("Failed to get pixel buffer from sample")
    
    # Convert or return raw buffer
    if return_png:
        result = _convert_pixelbuffer_to_png(pixel_buffer)
    else:
        # Return zero-copy memoryview
        CVPixelBufferLockBaseAddress(pixel_buffer, kCVPixelBufferLock_ReadOnly)
        try:
            base_address = CVPixelBufferGetBaseAddress(pixel_buffer)
            bytes_per_row = CVPixelBufferGetBytesPerRow(pixel_buffer)
            height = CVPixelBufferGetHeight(pixel_buffer)
            total_bytes = bytes_per_row * height
            
            # Create memoryview from buffer
            result = memoryview(ctypes.string_at(base_address, total_bytes))
        finally:
            CVPixelBufferUnlockBaseAddress(pixel_buffer, kCVPixelBufferLock_ReadOnly)
    
    return result
