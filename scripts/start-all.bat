@echo off
setlocal
cd /d "%~dp0"
call start-backend.bat
start "DataGuard Backend" cmd /k "cd /d %~dp0..\backend && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
timeout /t 2 /nobreak >nul
start "DataGuard Frontend" cmd /k "cd /d %~dp0..\frontend && npm run dev"
echo DataGuard is starting. Open http://127.0.0.1:5173
