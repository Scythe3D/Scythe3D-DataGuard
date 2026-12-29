@echo off
setlocal
cd /d "%~dp0\..\frontend"
if not exist node_modules call npm install
call npx playwright install chromium
call npm run test:e2e
