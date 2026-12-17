@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=platform\seed3D_env\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Missing Python environment. See README.md.
    pause
    exit /b 1
)
echo Starting 3D Maker and ComfyUI...
"%PYTHON%" platform\backend\launch_backend.py --open
if errorlevel 1 (
    echo Startup failed. Check work\launcher-error.log and work\comfyui-service.log.
    pause
    exit /b 1
)
