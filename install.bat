@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo === ClipForge Studio - instalacion ===

rem --- 1. Python 3.10+ (prefer the py launcher; "python" may be the Microsoft Store stub) ---
set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
if not defined PY (
  echo [ERROR] No encontre Python 3.10 o superior.
  echo Instalalo desde https://www.python.org/downloads/ marcando "Add python.exe to PATH" y volve a ejecutar install.bat.
  goto :fail
)

rem --- 2. Virtual environment: always use its own interpreter, never the global one ---
if not exist ".venv\Scripts\python.exe" (
  echo Creando el entorno .venv...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] No pude crear el entorno .venv.
    goto :fail
  )
)
set "VPY=%~dp0.venv\Scripts\python.exe"

"%VPY%" -m pip install --upgrade pip
if errorlevel 1 (
  echo [ERROR] No pude actualizar pip. Revisa la conexion a internet.
  goto :fail
)
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Fallo la instalacion base.
  goto :fail
)
"%VPY%" -c "import flask, waitress, numpy, cv2" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] La instalacion base quedo incompleta: falta flask, waitress, numpy u opencv.
  goto :fail
)

rem --- 3. AI components: optional for editing, required for transcription/YouTube ---
echo.
echo Instalando IA: transcripcion, traduccion y YouTube...
set "AI_OK=1"
"%VPY%" -m pip install -r requirements-ai.txt
if errorlevel 1 set "AI_OK=0"
if "%AI_OK%"=="1" "%VPY%" -c "import faster_whisper, yt_dlp, argostranslate" >nul 2>nul
if errorlevel 1 set "AI_OK=0"

rem --- 4. FFmpeg: detected the same way the app does (PATH, winget, scoop, choco, C:\ffmpeg) ---
set "FF_CHECK=from app.ffmpeg_utils import ffbin; import sys; sys.exit(0 if ffbin('ffmpeg') and ffbin('ffprobe') else 1)"
pushd backend
"%VPY%" -c "%FF_CHECK%" >nul 2>nul
set "FF_OK=%errorlevel%"
if not "%FF_OK%"=="0" (
  where winget >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Falta FFmpeg y no hay winget para instalarlo.
    echo Descargalo de https://www.gyan.dev/ffmpeg/builds/ y descomprimilo en C:\ffmpeg
  ) else (
    echo Instalando FFmpeg con winget...
    winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
    "%VPY%" -c "%FF_CHECK%" >nul 2>nul
    if not errorlevel 1 set "FF_OK=0"
  )
)
popd
if not "%FF_OK%"=="0" (
  echo [ERROR] FFmpeg no quedo disponible. Cerra esta ventana, abri una nueva y ejecuta install.bat otra vez.
  goto :fail
)

echo.
if "%AI_OK%"=="0" (
  echo [AVISO] El editor quedo instalado, pero la parte de IA no.
  echo Sin ella no funcionan la transcripcion, los subtitulos automaticos ni YouTube.
  echo Volve a ejecutar install.bat cuando tengas conexion.
  pause
  exit /b 2
)
echo Listo. Ejecuta run.bat para abrir el editor.
pause
exit /b 0

:fail
echo.
echo La instalacion NO termino. Lee el mensaje de arriba.
pause
exit /b 1
