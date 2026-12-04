#!/bin/sh
# Start Eszett on http://127.0.0.1:8766 (or the next free port; $PORT or --port to choose)
cd "$(dirname "$0")" && exec python3 app/server.py "$@"
