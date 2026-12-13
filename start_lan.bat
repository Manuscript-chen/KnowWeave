@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [KnowWeave] Starting LAN server on 0.0.0.0:8765 ...
powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | ForEach-Object { Write-Host ('  http://' + $_.IPAddress + ':8765') }"
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8765 --no-access-log
