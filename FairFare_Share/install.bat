@echo off
rem One-time setup: a Python virtual environment in FairFare\.venv with FairFare's packages.
rem Needs Python 3.12 or newer (https://www.python.org/downloads/).
cd /d "%~dp0"

set "PY="
for %%V in (3.14 3.13 3.12) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo FairFare needs Python 3.12 or newer: https://www.python.org/downloads/
  pause
  exit /b 1
)

echo Using %PY%
%PY% -m venv FairFare\.venv || goto :fail
FairFare\.venv\Scripts\python -m pip install --disable-pip-version-check -r FairFare\requirements.txt || goto :fail
echo.
echo Done. Start FairFare with run.bat
pause
exit /b 0

:fail
echo.
echo The setup failed; see the messages above.
pause
exit /b 1
