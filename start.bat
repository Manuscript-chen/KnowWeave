@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [KnowWeave] 正在启动知络多语言后端与前端工作台 (http://localhost:8765) ...
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8765 --no-access-log
