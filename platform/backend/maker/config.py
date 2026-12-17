import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")
GENERATED_DIR = Path(os.getenv("GENERATED_DIR", BASE_DIR / "static/generated")).resolve()
FRONTEND = BASE_DIR.parent / "frontend"
WORK_DIR = BASE_DIR.parents[1] / "work"

# ── ComfyUI 配置 ────────────────────────────────────────────
COMFYUI_URL = os.getenv("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/")
COMFYUI_CHECKPOINT = os.getenv("COMFYUI_CHECKPOINT", "sd_xl_base_1.0.safetensors")
COMFYUI_TIMEOUT = float(os.getenv("COMFYUI_TIMEOUT", "600"))
COMFYUI_WIDTH = int(os.getenv("COMFYUI_WIDTH", "1024"))
COMFYUI_HEIGHT = int(os.getenv("COMFYUI_HEIGHT", "1024"))

# ── Hunyuan3D 2.0 配置 ────────────────────────────────────────
HUNYUAN3D_PYTHON = os.getenv("HUNYUAN3D_PYTHON", "python")
HUNYUAN3D_MODEL = os.getenv("HUNYUAN3D_MODEL", "tencent/Hunyuan3D-2mini")
HUNYUAN3D_STEPS = int(os.getenv("HUNYUAN3D_STEPS", "30"))
HUNYUAN3D_TEX = os.getenv("HUNYUAN3D_TEX", "true").lower() in ("1", "true", "yes")
HUNYUAN3D_OCTREE_RES = int(os.getenv("HUNYUAN3D_OCTREE_RES", "256"))
HUNYUAN3D_TIMEOUT = int(os.getenv("HUNYUAN3D_TIMEOUT", "600"))
