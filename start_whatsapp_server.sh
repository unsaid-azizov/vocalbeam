#!/bin/bash

# Start Xvfb on display :99
Xvfb :99 -screen 0 1920x1080x24 &
XVFB_PID=$!

# Wait for Xvfb to start
sleep 2

# Export DISPLAY
export DISPLAY=:99

# Start the Python server
uv run python whatsapp_server.py

# Cleanup: kill Xvfb when the server stops
kill $XVFB_PID
