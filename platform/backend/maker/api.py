import os
import subprocess
from threading import RLock

import httpx
from flask import Flask, current_app, request, send_from_directory
from flask_cors import CORS

from . import comfyui_service, config, images, models, storage

_gpu = RLock()


def field(name):
    body = request.get_json(silent=True)
    value = body.get(name) if isinstance(body, dict) else None
    return value.strip() if isinstance(value, str) else ""


def error(message, status=400):
    return {"success": False, "error": message}, status


def status(ready):
    return {
        "success": True, "flask_ok": True, "image_backend": "comfyui-sdxl",
        "mobile_api_version": 2, "pure_stl_fast_mode": True,
        "capabilities": ["stl_direct", "gray_mesh", "gpu_telemetry"],
        "comfyui_url": config.COMFYUI_URL, "comfyui_ok": ready,
        "3d_backend": "hunyuan3d", "hunyuan3d_model": config.HUNYUAN3D_MODEL,
    }


def start_backend():
    try:
        comfyui_service.ensure_comfyui(config.COMFYUI_URL)
    except (RuntimeError, OSError) as exc:
        return error(str(exc), 503)
    return status(True)


def execute(operation, *args, needs_comfy=False):
    # ComfyUI and Hunyuan share a single GPU in the local Flask process.
    with _gpu:
        try:
            if needs_comfy:
                startup = start_backend()
                if isinstance(startup, tuple):
                    return startup
            return {"success": True, **operation(*args)}
        except ValueError as exc:
            return error(str(exc))
        except FileNotFoundError as exc:
            return error(str(exc), 404)
        except (TimeoutError, httpx.TimeoutException, subprocess.TimeoutExpired):
            return error("生成超时，请稍后重试", 504)
        except httpx.ConnectError:
            return error("图片服务连接中断，请检查 work/comfyui-service.log", 503)
        except Exception as exc:
            current_app.logger.exception("Generation failed")
            return error(str(exc), 502)


def create_app():
    app = Flask(__name__, static_folder=None)
    CORS(app, origins=os.getenv("FRONTEND_ORIGIN", "*"))

    @app.get("/")
    def index():
        return send_from_directory(config.FRONTEND, "index.html")

    @app.get("/api/health")
    def health():
        return status(comfyui_service.is_ready(config.COMFYUI_URL))

    app.add_url_rule("/api/start-backend", view_func=start_backend, methods=["POST"])

    @app.get("/static/generated/<path:filename>")
    def generated(filename):
        try:
            path = storage.find(filename)
        except (FileNotFoundError, ValueError):
            return error("找不到生成文件", 404)
        return send_from_directory(path.parent, path.name)

    @app.post("/api/generate-image")
    def generate_image():
        subject = field("subject") or field("prompt")
        if not subject:
            return error("请输入主体（物体）描述")
        return execute(images.generate, subject, field("adjective"), needs_comfy=True)

    @app.post("/api/generate-3d")
    def generate_3d():
        if not field("prompt"):
            return error("请输入生成描述")
        if not field("image_url"):
            return error("请先生成图片")
        return execute(models.generate, field("prompt"), field("image_url"))

    from . import mobile_jobs
    mobile_jobs.register(app, _gpu, config.WORK_DIR / "mobile_jobs")
    return app
