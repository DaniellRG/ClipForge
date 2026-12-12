@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecuta install.bat
  pause
  exit /b 1
)
set "VPY=%~dp0.venv\Scripts\python.exe"
"%VPY%" -m pip install -U -r requirements.txt -r requirements-ai.txt
if errorlevel 1 (
  echo [ERROR] No se pudo actualizar. Revisa la conexion y volve a intentar.
  pause
  exit /b 1
)
echo Listo: componentes actualizados.
pause
