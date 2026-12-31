@echo off
setlocal EnableExtensions
cd /d "%~dp0..\backend"

set "PYEXE=python"
where python >nul 2>nul
if errorlevel 1 (
  if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  ) else (
    echo Python was not found.
    exit /b 1
  )
)

if not exist ".venv\Scripts\python.exe" (
  "%PYEXE%" -m venv .venv
  if errorlevel 1 exit /b 1
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

if exist "data-e2e" rmdir /s /q "data-e2e"
set "DATAGUARD_DATABASE_URL=sqlite:///./data-e2e/dataguard.db"
set "DATAGUARD_DATA_DIRECTORY=./data-e2e"

echo Starting DataGuard E2E backend on http://127.0.0.1:8000
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
