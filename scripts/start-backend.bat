@echo off
setlocal
cd /d "%~dp0"
if not exist ..\backend\.venv\Scripts\python.exe (
  echo Creating Python virtual environment...
  python -m venv ..\backend\.venv
)
echo Installing backend dependencies...
..\backend\.venv\Scripts\python.exe -m pip install -r ..\backend\requirements.txt
if errorlevel 1 exit /b 1
..\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir ..\backend --host 127.0.0.1 --port 8000 --reload
