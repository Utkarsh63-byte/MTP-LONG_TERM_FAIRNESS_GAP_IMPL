@echo off
rem Start FairFare (web app, REST API and WebSocket) on http://127.0.0.1:%PORT% (default 8000).
rem   set PORT=8001            another port
rem   set FAIRFARE_CITY=chicago  or bengaluru
cd /d "%~dp0"

if not exist FairFare\.venv\Scripts\python.exe (
  echo Run install.bat first.
  pause
  exit /b 1
)
if not defined PORT set "PORT=8000"

echo.
echo   FairFare       http://127.0.0.1:%PORT%
echo   Rider          http://127.0.0.1:%PORT%/rider
echo   Driver         http://127.0.0.1:%PORT%/driver?id=200   (Ramesh; 201 Suresh, 202 Mohan)
echo   Control room   http://127.0.0.1:%PORT%/control
echo.
echo   The first start takes up to a minute. Stop with Ctrl+C.
echo.
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
cd FairFare\backend
..\.venv\Scripts\python -m uvicorn fairfare.api.app:app --host 127.0.0.1 --port %PORT%
pause
