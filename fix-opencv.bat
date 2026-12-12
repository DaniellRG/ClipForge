@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Primero ejecuta install.bat & pause & exit /b 1)
call .venv\Scripts\activate.bat
echo Instalando OpenCV 4 (version compatible) (cierra run.bat antes de seguir)...
pip uninstall -y opencv-python opencv-python-headless opencv-contrib-python opencv-contrib-python-headless
pip install --no-cache-dir --force-reinstall "opencv-python-headless>=4.9,<5"
python -c "import cv2; print('OpenCV OK', cv2.__version__, hasattr(cv2,'CascadeClassifier'))"
echo.
echo Listo. Abri run.bat de nuevo.
pause
