#!/bin/bash
# Build script for AppleSpeechService

cd "$(dirname "$0")"

echo "Building AppleSpeechService..."
swift build -c release

if [ $? -eq 0 ]; then
    echo "Build successful!"
    echo "Binary location: $(pwd)/.build/release/AppleSpeechService"
else
    echo "Build failed!"
    exit 1
fi
