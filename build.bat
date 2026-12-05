@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import sys,struct; assert sys.version_info >= (3,11) and struct.calcsize('P') == 8, 'Python 3.11+ x64 required'"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
rem Avoid collecting unrelated DLLs from development tools on PATH.
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem"
".venv\Scripts\python.exe" scripts\release.py
if errorlevel 1 goto failed
echo Build complete: AI_CRM_release\AI_CRM.exe
exit /b 0
:failed
echo Build failed. Check the output above.
exit /b 1
