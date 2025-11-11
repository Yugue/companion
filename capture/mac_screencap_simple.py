"""
Simplified screenshot capture using ScreenCaptureKit - debugging version
"""
import time
import threading
from typing import Optional

import objc
from Foundation import NSObject, NSRunLoop, NSDate, NSDefaultRunLoopMode
import dispatch
import ScreenCaptureKit
from CoreMedia import CMSampleBufferGetImageBuffer
from Quartz.CoreVideo import (
    CVPixelBufferGetWidth,
    CVPixelBufferGetHeight,
    CVPixelBufferGetBytesPerRow,
    kCVPixelFormatType_32BGRA,
)


SCStreamOutput = objc.protocolNamed('SCStreamOutput')


class SimpleCaptureDelegate(NSObject, protocols=[SCStreamOutput]):
    def init(self):
        self = objc.super(SimpleCaptureDelegate, self).init()
        if self is None:
            return None
        self.sample_buffer = None
        self.done = threading.Event()
        return self
    
    def stream_didOutputSampleBuffer_ofType_(self, stream, sampleBuffer, outputType):
        if outputType == ScreenCaptureKit.SCStreamOutputTypeScreen:
            self.sample_buffer = sampleBuffer
            self.done.set()
            stream.stopCaptureWithCompletionHandler_(None)


def capture_simple() -> Optional[dict]:
    """Capture screen and return buffer info"""
    # Get shareable content
    content = None
    ready = threading.Event()
    
    def handler(c, e):
        nonlocal content
        content = c
        ready.set()
    
    ScreenCaptureKit.SCShareableContent.getShareableContentWithCompletionHandler_(handler)
    ready.wait(timeout=2.0)
    
    if not content:
        return None
    
    displays = content.displays()
    if not displays:
        return None
    
    display = displays[0]
    
    # Setup
    filter = ScreenCaptureKit.SCContentFilter.alloc().initWithDisplay_excludingWindows_(display, [])
    config = ScreenCaptureKit.SCStreamConfiguration.alloc().init()
    config.setWidth_(display.width())
    config.setHeight_(display.height())
    config.setPixelFormat_(kCVPixelFormatType_32BGRA)
    config.setShowsCursor_(False)
    
    stream = ScreenCaptureKit.SCStream.alloc().initWithFilter_configuration_delegate_(filter, config, None)
    
    delegate = SimpleCaptureDelegate.alloc().init()
    stream.addStreamOutput_type_sampleHandlerQueue_error_(
        delegate,
        ScreenCaptureKit.SCStreamOutputTypeScreen,
        dispatch.dispatch_get_main_queue(),
        None
    )
    
    # Start
    started = threading.Event()
    def start_handler(e):
        started.set()
    
    stream.startCaptureWithCompletionHandler_(start_handler)
    started.wait(timeout=2.0)
    
    # Wait for capture with runloop
    start_time = time.time()
    while not delegate.done.is_set() and time.time() - start_time < 3.0:
        NSRunLoop.currentRunLoop().runMode_beforeDate_(
            NSDefaultRunLoopMode,
            NSDate.dateWithTimeIntervalSinceNow_(0.1)
        )
    
    # Get buffer info
    if delegate.sample_buffer:
        pixel_buffer = CMSampleBufferGetImageBuffer(delegate.sample_buffer)
        if pixel_buffer:
            width = CVPixelBufferGetWidth(pixel_buffer)
            height = CVPixelBufferGetHeight(pixel_buffer)
            bytes_per_row = CVPixelBufferGetBytesPerRow(pixel_buffer)
            
            print(f"✅ Captured: {width}x{height}, {bytes_per_row} bytes/row")
            
            # Try to save using screenshot API instead
            return {
                "width": width,
                "height": height,
                "bytes_per_row": bytes_per_row,
                "pixel_buffer": pixel_buffer
            }
    
    return None


if __name__ == "__main__":
    result = capture_simple()
    if result:
        print(f"Success: {result['width']}x{result['height']}")
    else:
        print("Failed to capture")
