@echo off
setlocal

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"

set "PYTHON_EXE=%PROJECT_DIR%\platform\seed3D_env\Scripts\pythonw.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%PROJECT_DIR%\platform\seed3D_env\Scripts\python.exe"
set "LAUNCHER_PY=%PROJECT_DIR%\platform\backend\launch_backend.py"

if not exist "%PYTHON_EXE%" (
    echo [ERROR] Python executable not found: %PYTHON_EXE%
    exit /b 1
)
if not exist "%LAUNCHER_PY%" (
    echo [ERROR] Launcher script not found: %LAUNCHER_PY%
    exit /b 1
)

reg add "HKCU\Software\Classes\maker3d" /ve /d "URL:3D Maker Local Launcher" /f >nul
reg add "HKCU\Software\Classes\maker3d" /v "URL Protocol" /d "" /f >nul
reg add "HKCU\Software\Classes\maker3d\shell\open\command" /ve /d "\"%PYTHON_EXE%\" \"%LAUNCHER_PY%\"" /f >nul

if errorlevel 1 (
    echo [ERROR] Failed to register maker3d:// protocol.
    exit /b 1
)

echo [OK] Registered maker3d:// local launcher protocol.
echo Command: "%PYTHON_EXE%" "%LAUNCHER_PY%"
endlocal