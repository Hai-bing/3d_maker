"""Silent local launcher for 3D Maker backend (Flask + ComfyUI).

Invoked by the Windows `maker3d://start` protocol handler (fixed command, no URL args)
so the frontend can start the local backend with one click and zero console windows.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from maker.config import BASE_DIR, WORK_DIR

WORK_DIR.mkdir(parents=True, exist_ok=True)

PORT = int(os.getenv("PORT", "5000"))
FLASK_HEALTH_URL = f"http://127.0.0.1:{PORT}/api/health"



def _flask_is_ready() -> bool:
    try:
        res = httpx.get(FLASK_HEALTH_URL, timeout=2.5, trust_env=False)
        return res.is_success
    except Exception:
        return False


def _ensure_flask() -> None:
    if _flask_is_ready():
        return

    venv_scripts = BASE_DIR.parent / "seed3D_env" / "Scripts"
    python_exe = venv_scripts / "pythonw.exe"
    if not python_exe.is_file():
        python_exe = venv_scripts / "python.exe"
    if not python_exe.is_file():
        python_exe = Path(sys.executable)

    stdout_log = (WORK_DIR / "flask-service.log").open("ab")
    stderr_log = (WORK_DIR / "flask-service-error.log").open("ab")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        subprocess.Popen(
            [str(python_exe), str(BASE_DIR / "app.py")],
            cwd=str(BASE_DIR.parent),
            stdout=stdout_log,
            stderr=stderr_log,
            creationflags=flags,
            close_fds=True,
        )
    finally:
        stdout_log.close()
        stderr_log.close()

    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        if _flask_is_ready():
            return
        time.sleep(0.6)
    raise RuntimeError("Flask 启动超时")


def main() -> None:
    # Start Flask first so the frontend immediately sees the server online
    # and can display real-time progress while ComfyUI initializes.
    _ensure_flask()
    response = httpx.post(f"http://127.0.0.1:{PORT}/api/start-backend", timeout=float(os.getenv("COMFYUI_START_TIMEOUT", "120")) + 15, trust_env=False)
    response.raise_for_status()


if __name__ == "__main__":
    try:
        main()
        if "--open" in sys.argv:
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{PORT}/")
    except Exception as exc:
        err_log = WORK_DIR / "launcher-error.log"
        err_log.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {exc}\n", encoding="utf-8")
        sys.exit(1)
