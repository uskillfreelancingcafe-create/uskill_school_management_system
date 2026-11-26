#!/bin/bash

# Navigate to project directory
cd "/Volumes/Main/SMS/school_management_system" || exit 1

echo "======================================================"
echo "    Starting School Management System (Local Server)  "
echo "======================================================"
echo ""

# Check if port 8000 is already in use
PID=$(lsof -ti :8000)

if [ -n "$PID" ]; then
    echo "Server is already running on port 8000 (PID: $PID)!"
    echo "Opening your web browser..."
    open "http://127.0.0.1:8000"
    echo ""
    echo "Done! Website opened at http://127.0.0.1:8000"
    echo "Press Enter to close this window..."
    read -r
else
    echo "Starting server on http://127.0.0.1:8000..."
    
    # Launch Django server
    ./venv/bin/python manage.py runserver 0.0.0.0:8000 &
    SERVER_PID=$!
    
    # Wait for server to become responsive
    echo "Waiting for server to initialize..."
    for i in {1..20}; do
        if lsof -i :8000 >/dev/null 2>&1; then
            break
        fi
        sleep 0.5
    done
    
    LOCAL_IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "127.0.0.1")
    echo "Server is active! Opening web browser..."
    open "http://127.0.0.1:8000"
    echo ""
    echo "======================================================"
    echo "  Server is RUNNING!"
    echo "  This Mac:              http://127.0.0.1:8000"
    echo "  Mobile / Other Devices: http://$LOCAL_IP:8000 (same Wi-Fi)"
    echo ""
    echo "  Keep this window open while using the application."
    echo "  To STOP the server: Press Ctrl+C in this window."
    echo "======================================================"
    echo ""
    
    # Wait for server process
    wait $SERVER_PID
fi
