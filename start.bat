@echo off
chcp 65001 >nul
title 3D Maker - 启动中...

:: ── 可配置路径 ──────────────────────────────
:: ComfyUI 安装目录：改成你自己的路径，或设置环境变量 COMFYUI_DIR
:: COMFYUI_DIR 可在 backend/.env 中配置；默认使用用户目录下的 ComfyUI

:: 项目根目录：按本脚本所在位置自动检测，无需修改
set "PROJECT_DIR=%~dp0"

echo ============================================
echo   3D Maker 平台启动
echo ============================================
echo.

:: ── 1. ComfyUI ──────────────────────────────
echo [1/2] 启动 ComfyUI (端口 8188)...
"%PROJECT_DIR%platform\seed3D_env\Scripts\python.exe" "%PROJECT_DIR%platform\backend\comfy_service.py"
if errorlevel 1 (
    echo    图片服务启动失败，已停止。请检查 work\comfyui-service.log
    pause
    exit /b 1
)

:: 等待 ComfyUI 就绪
echo    等待 ComfyUI 就绪...
echo    ComfyUI 已就绪 ✓

:: ── 2. Flask ────────────────────────────────
:flask_start
echo [2/2] 启动 Flask 后端 (端口 5000)...
curl --noproxy "*" -fsS --max-time 3 http://127.0.0.1:5000/api/health >nul 2>&1
if errorlevel 1 start "3D-Maker-Flask" /D "%PROJECT_DIR%platform" /MIN cmd /c "seed3D_env\Scripts\python.exe backend\app.py"

:: 等待 Flask 就绪
echo    等待 Flask 就绪...
set /a WAIT_COUNT=0
:wait_flask
timeout /t 2 /nobreak >nul
set /a WAIT_COUNT+=1
if %WAIT_COUNT% GEQ 30 (
    echo Flask 启动超时，请检查后端窗口。
    pause
    exit /b 1
)
curl --noproxy "*" -fsS --max-time 3 http://127.0.0.1:5000/api/health >nul 2>&1
if errorlevel 1 goto wait_flask
echo    Flask 已就绪 ✓

:: ── 完成 ────────────────────────────────────
echo.
echo ============================================
echo   启动完成！浏览器打开:
echo   http://localhost:5000
echo ============================================
echo.
echo 关闭此窗口不会影响运行中的服务。
echo 要停止服务，请关闭 ComfyUI 和 Flask 窗口。
pause
