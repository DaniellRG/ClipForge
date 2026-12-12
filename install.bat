@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === ClipForge Studio - instalacion ===
where python >nul 2>nul || (echo Falta Python 3.10+ . Instalalo desde python.org y marca "Add to PATH". & pause & exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo Fallo la instalacion base. & pause & exit /b 1)
echo.
echo Instalando IA (transcripcion y YouTube)...
pip install -r requirements-ai.txt
where ffmpeg >nul 2>nul || (
  echo Instalando FFmpeg con winget...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  echo Si FFmpeg no se detecta, cerra y volve a abrir esta ventana.
)
echo.
echo Listo. Ejecuta run.bat para abrir el editor.
pause
