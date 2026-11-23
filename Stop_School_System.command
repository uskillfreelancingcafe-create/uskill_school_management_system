#!/bin/bash

echo "======================================================"
echo "    Stopping School Management System Server          "
echo "======================================================"
echo ""

PID=$(lsof -ti :8000)

if [ -n "$PID" ]; then
    echo "Found active server on port 8000 (PID: $PID)."
    kill -15 $PID 2>/dev/null || kill -9 $PID 2>/dev/null
    sleep 1
    if lsof -i :8000 >/dev/null 2>&1; then
        kill -9 $(lsof -ti :8000) 2>/dev/null
    fi
    echo "Server stopped successfully."
else
    echo "No server was running on port 8000."
fi

echo ""
echo "Done. This window will close in 3 seconds..."
sleep 3
