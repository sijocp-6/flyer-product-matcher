@echo off
echo ==========================================
echo    New Flyer Creator - Starting...
echo ==========================================
echo.

REM Change to the application directory
cd /d "%~dp0"

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python 3.8 or higher
    pause
    exit /b 1
)

REM Activate virtual environment if it exists
if exist "venv\Scripts\activate.bat" (
    echo Activating virtual environment...
    call "venv\Scripts\activate.bat"
) else (
    echo Using system Python...
)

echo.
echo Starting Flask server...
echo.
echo The application will open at: http://127.0.0.1:5000
echo.
echo Press Ctrl+C to stop the server
echo ==========================================
echo.

REM Start the Flask application in background
start /B python app.py

REM Wait a few seconds for Flask to start
echo Waiting for server to start...
timeout /t 3 /nobreak >nul

REM Minimize the CMD window
powershell -WindowStyle Minimized -Command ""

REM Open browser
echo Opening browser...
start http://127.0.0.1:5000

echo.
echo Browser opened! The server is running in the background.
echo Press any key to stop the server and close this window...
pause >nul

REM Stop the Flask server
taskkill /F /IM python.exe >nul 2>&1
echo Server stopped.
