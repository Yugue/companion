#!/bin/bash
# Run the AI Companion Server

echo "🚀 Starting AI Companion Server..."
echo ""

# Use the user's Python 3.13 or fall back to python3
if [ -x "/usr/local/bin/python3.13" ]; then
    /usr/local/bin/python3.13 server.py
else
    python3 server.py
fi
