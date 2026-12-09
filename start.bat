@echo off
setlocal
cd /d "%~dp0"

if not "%~1"=="" (
    uv run python run.py %*
    exit /b %errorlevel%
)

echo Launching LocalPDF Studio...
echo Options: start.bat --web ^| --port 8080 ^| --mcp ^| --console

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" run.py
    exit /b 0
)

uv run python run.py
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%
