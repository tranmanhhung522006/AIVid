@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
if not exist .venv\Scripts\python.exe goto fail
.venv\Scripts\python.exe -c "import fastapi, uvicorn, PIL, psycopg"
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 goto fail
)
echo Starting AIVid local. Your films are stored in data\cinema.
.venv\Scripts\python.exe launch_local.py
pause
exit /b
:fail
echo Install Python 3.11+ and rerun this launcher.
pause
exit /b 1
