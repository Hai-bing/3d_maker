"""Bounded, serialized startup of the local image service."""
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

import httpx

_lock = threading.Lock()
_process = None


def is_ready(url):
    try:
        response = httpx.get(f"{url}/system_stats", timeout=3, trust_env=False)
        return response.is_success and isinstance(response.json().get("system"), dict)
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def ensure_comfyui(url):
    global _process
    if is_ready(url):
        return
    with _lock:
        if is_ready(url):
            return
        address = urlsplit(url)
        if address.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise RuntimeError("远程图片服务不可用，请检查 COMFYUI_URL 和服务状态")
        directory = Path(os.getenv("COMFYUI_DIR", str(Path.home() / "ComfyUI")))
        if not (directory / "main.py").is_file():
            raise RuntimeError("未找到图片服务，请将 COMFYUI_DIR 配置为 ComfyUI 安装目录")
        log_path = Path(__file__).resolve().parents[2] / "work" / "comfyui-service.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if _process is None or _process.poll() is not None:
            python = os.getenv("COMFYUI_PYTHON", sys._base_executable)
            with log_path.open("ab") as log:
                _process = subprocess.Popen(
                    [python, "main.py", "--port", str(address.port or 8188)],
                    cwd=directory, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        deadline = time.monotonic() + float(os.getenv("COMFYUI_START_TIMEOUT", "120"))
        while time.monotonic() < deadline:
            if is_ready(url):
                return
            if _process.poll() is not None:
                raise RuntimeError(f"图片服务启动失败，请检查日志：{log_path}")
            time.sleep(1)
        raise RuntimeError(f"图片服务启动超时，请稍后重试；日志：{log_path}")


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
    try:
        ensure_comfyui(os.getenv("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/"))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
