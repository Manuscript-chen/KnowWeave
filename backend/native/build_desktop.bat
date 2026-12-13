@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_desktop.ps1" %*
exit /b %errorlevel%
