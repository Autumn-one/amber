@echo off
cd /d "%~dp0"
chcp 65001 >nul 2>&1
echo =========================================
echo Amber - Espanso GUI Manager
echo =========================================
echo.

echo [i] Run as Administrator if global hotkeys do not work.
echo.

echo [..] Starting Amber...
echo [..] If already running, the previous instance will be closed.
set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" (
    "%PY%" -X utf8 main.py
) else (
    uv run main.py
)