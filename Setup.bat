@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 goto py312
py -3 -c "import sys; assert (3,11) <= sys.version_info < (3,15)" >nul 2>&1
if not errorlevel 1 goto pyany
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto installed
echo Python 3.12 is required for AIVid.
echo This can install official Python using Windows Package Manager.
choice /c YN /n /m "Install Python now? [Y/N] "
if errorlevel 2 goto cancelled
where winget >nul 2>&1
if errorlevel 1 goto pythonhelp
winget install --id Python.Python.3.12 --exact --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto pythonhelp
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto installed
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 goto py312
goto pythonhelp
:py312
py -3.12 -m venv .venv
goto checkvenv
:pyany
py -3 -m venv .venv
goto checkvenv
:installed
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv
:checkvenv
if errorlevel 1 goto failed
if not exist ".venv\Scripts\python.exe" goto failed
:install
".venv\Scripts\python.exe" local_manager.py setup
if errorlevel 1 goto failed
echo.
echo Done. Double-click Start.bat.
pause
exit /b 0
:pythonhelp
echo Install Python 3.12 from https://www.python.org/downloads/windows/
echo Then double-click Setup.bat again.
:failed
echo Setup was not completed. Read the message above. Re-run to resume downloads.
pause
exit /b 1
:cancelled
echo Setup cancelled.
exit /b 2
