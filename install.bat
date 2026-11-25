@echo off
setlocal enabledelayedexpansion
REM POS Agent 1-Click Installer for Windows (CMD / batch)
REM Usage: install.bat https://your-ngrok-url.ngrok-free.dev [agent-token]
set MAIN_SERVER_URL=%~1
if "%MAIN_SERVER_URL%"=="" (
    echo ERROR: Pass your central server URL as the first argument.
    echo Usage: install.bat https://your-ngrok-url.ngrok-free.dev
    exit /b 1
)
set AGENT_TOKEN=%~2
if "%AGENT_TOKEN%"=="" set AGENT_TOKEN=store-%COMPUTERNAME%

echo ==========================================
echo       Installing Local POS Agent
echo ==========================================
echo Central Server: %MAIN_SERVER_URL%
echo Agent Token:    %AGENT_TOKEN%

REM --- Ensure a working Python (skip the Windows Store stub) ---
set PY=
for /d %%d in ("%LOCALAPPDATA%\Programs\Python\*") do (
    if exist "%%d\python.exe" set PY=%%d\python.exe
)
if not defined PY (
    for /d %%d in ("C:\Python\*") do (
        if exist "%%d\python.exe" set PY=%%d\python.exe
    )
)
if not defined PY where python.exe 2>nul >nul && set PY=python.exe
if not defined PY (
    echo ERROR: No working Python 3 found.
    echo Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
    exit /b 1
)
echo Using Python: %PY%

if not exist venv (
    echo Creating virtual environment...
    %PY% -m venv venv
    if not exist venv\Scripts\pip.exe (
        echo ERROR: Virtual environment creation failed.
        exit /b 1
    )
)

echo Installing dependencies...
call venv\Scripts\activate
pip install -q -r requirements.txt

python -c "import json, os; p = os.path.expanduser('~/.pos_agent'); os.makedirs(p, exist_ok=True); f = os.path.join(p, 'config.json'); c = json.load(open(f)) if os.path.exists(f) else {}; c.update(main_server_url='%MAIN_SERVER_URL%', agent_token='%AGENT_TOKEN%'); json.dump(c, open(f, 'w'), indent=2)"

echo Starting POS Agent...
start /b python agent.py
timeout /t 2 >nul
start http://127.0.0.1:8765
echo Setup complete!