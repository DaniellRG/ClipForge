@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
pip install -U -r requirements.txt -r requirements-ai.txt
pip install -U yt-dlp
pause
