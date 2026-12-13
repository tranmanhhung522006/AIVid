@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\install.json" call Setup.bat
if not exist "runtime\install.json" goto failed
if not exist ".venv\Scripts\python.exe" goto failed
".venv\Scripts\python.exe" local_manager.py start
if errorlevel 1 goto failed
exit /b 0
:failed
echo AIVid did not start. Check the messages above and runtime\logs.
pause
exit /b 1
