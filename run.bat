@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Primero ejecuta install.bat & pause & exit /b 1)
call .venv\Scripts\activate.bat
cd backend
start "" http://127.0.0.1:8000
python -m app.main
pause
