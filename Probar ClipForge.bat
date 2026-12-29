@echo off
setlocal
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq ClipForgeStudio.exe" /NH | find /I "ClipForgeStudio.exe" >nul
if not errorlevel 1 (
    echo Guarda tu trabajo y cierra ClipForge Studio antes de abrir la prueba.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\pythonw.exe" (
    echo Falta el entorno de escritorio de ClipForge.
    pause
    exit /b 1
)
set "CLIPFORGE_STORAGE=%LOCALAPPDATA%\ClipForgeStudio-Preview\Data"
set "WEBVIEW2_USER_DATA_FOLDER=%LOCALAPPDATA%\ClipForgeStudio-Preview\WebView2"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0backend\desktop_entry.py"
