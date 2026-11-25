@echo off
TITLE School Management System - Local Server
COLOR 0A

echo ======================================================
echo    Starting School Management System (Windows)
echo ======================================================
echo.

cd /d "%~dp0"

IF NOT EXIST "venv\Scripts\python.exe" (
    echo [!] Virtual environment not found. Setting up venv...
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -r requirements.txt
) ELSE (
    call venv\Scripts\activate.bat
)

echo [*] Applying migrations...
python manage.py migrate

echo [*] Starting server on http://localhost:8000...
echo.
echo ======================================================
echo   Server is running at: http://localhost:8000
echo   Open your browser and navigate to http://localhost:8000
echo   To STOP the server, close this window or press Ctrl+C.
echo ======================================================
echo.

start http://localhost:8000
python manage.py runserver 0.0.0.0:8000

pause
