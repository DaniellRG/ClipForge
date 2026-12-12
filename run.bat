@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecuta install.bat
  pause
  exit /b 1
)
cd backend
rem The server opens the browser itself once it answers; it also explains port conflicts.
"%~dp0.venv\Scripts\python.exe" -m app.main --open
if errorlevel 1 pause
