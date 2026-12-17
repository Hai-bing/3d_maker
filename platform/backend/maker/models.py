import logging
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import httpx

from . import config, storage
from .workflow import translate


def release_gpu():
    try:
        response = httpx.post(
            f"{config.COMFYUI_URL}/free",
            json={"unload_models": True, "free_memory": True},
            timeout=10, trust_env=False,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logging.warning("ComfyUI 显存释放失败: %s", exc)


def run_worker(image: Path, output: Path, *, steps=None, octree_resolution=None, enable_tex=None):
    steps = config.HUNYUAN3D_STEPS if steps is None else max(10, min(60, steps))
    resolution = config.HUNYUAN3D_OCTREE_RES if octree_resolution is None else max(128, min(384, octree_resolution))
    texture = config.HUNYUAN3D_TEX if enable_tex is None else enable_tex
    cmd = [
        config.HUNYUAN3D_PYTHON, str(Path(__file__).with_name("hunyuan3d_worker.py")),
        str(image), str(output), "--model", config.HUNYUAN3D_MODEL,
        "--steps", str(steps),
        "--octree-resolution", str(resolution),
    ]
    if texture:
        cmd.append("--tex")
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONFAULTHANDLER": "1", "PYTHONIOENCODING": "utf-8"},
        timeout=config.HUNYUAN3D_TIMEOUT, cwd=config.BASE_DIR,
    )
    if result.returncode:
        logging.error("Hunyuan3D: %s", result.stderr)
        code = result.returncode & 0xFFFFFFFF
        detail = result.stderr.strip().split("\n")[-1]
        raise RuntimeError(f"Hunyuan3D 进程退出 0x{code:08X} {detail}")


def generate(prompt: str, image_url: str, *, steps=None, octree_resolution=None,
             enable_tex=None, stl_only=False) -> dict:
    image = storage.source_image(image_url)
    if not image.is_relative_to(storage.GENERATED_DIR):
        folder = storage.subject_dir(translate(prompt))
        target = storage.checked(folder, image.name)
        shutil.copy2(image, target)
        image = target
    release_gpu()
    # Only publish completed exports. A failed retry must never return an old GLB.
    with TemporaryDirectory(dir=image.parent) as temp:
        suffixes = (".stl",) if stl_only else (".glb", ".stl")
        output = Path(temp) / ("mesh" + suffixes[0])
        if not stl_only and steps is None and octree_resolution is None and enable_tex is None:
            run_worker(image, output)
        else:
            run_worker(image, output, steps=steps, octree_resolution=octree_resolution,
                       enable_tex=False if stl_only else enable_tex)
        for suffix in suffixes:
            artifact = output.with_suffix(suffix)
            if not artifact.is_file() or not artifact.stat().st_size:
                raise RuntimeError(f"未生成 {suffix} 文件")
        for suffix in suffixes:
            output.with_suffix(suffix).replace(image.with_suffix(suffix))
    return {"model_url": storage.url(image.with_suffix(suffixes[0])),
            "stl_url": storage.url(image.with_suffix(".stl"))}
