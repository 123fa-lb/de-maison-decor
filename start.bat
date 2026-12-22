@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
start "" /min cmd /c "timeout /t 6 /nobreak >nul & start http://localhost:8000"
.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
