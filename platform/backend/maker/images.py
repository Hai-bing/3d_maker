import json
import time
import uuid

import httpx

from . import storage
from .config import COMFYUI_URL, COMFYUI_TIMEOUT
from .workflow import build_workflow, translate


def _wait(client: httpx.Client, prompt_id: str) -> tuple[str, str, str]:
    deadline = time.monotonic() + COMFYUI_TIMEOUT
    if not prompt_id:
        raise RuntimeError("ComfyUI 未返回任务 ID")

    while time.monotonic() < deadline:
        response = client.get(f"{COMFYUI_URL}/history/{prompt_id}")
        response.raise_for_status()
        history = response.json().get(prompt_id)
        if history and history.get("status", {}).get("status_str") == "error":
            raise RuntimeError("ComfyUI 工作流执行失败")
        if history and history.get("outputs"):
            for node_output in history["outputs"].values():
                images = node_output.get("images", [])
                if images:
                    image = images[0]
                    return image["filename"], image.get("subfolder", ""), image.get("type", "output")
        time.sleep(1.5)
    raise TimeoutError(f"ComfyUI 任务超过 {int(COMFYUI_TIMEOUT)} 秒仍未完成")


def generate(subject: str, adjective: str = '', seed: int | None = None) -> dict:
    english = translate(subject)
    folder = storage.subject_dir(english)
    actual_seed = (uuid.uuid4().int if seed is None else seed) % 2**32
    graph = build_workflow(subject, adjective, actual_seed, english_subject=english)
    with httpx.Client(timeout=30, trust_env=False) as client:
        response = client.post(f"{COMFYUI_URL}/prompt", json={
            "prompt": graph, "client_id": str(uuid.uuid4()),
        })
        response.raise_for_status()
        job = response.json().get("prompt_id")
        filename, subfolder, kind = _wait(client, job)
        image = client.get(f"{COMFYUI_URL}/view", timeout=60, params={
            "filename": filename, "subfolder": subfolder, "type": kind,
        })
        image.raise_for_status()
    if not image.content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("ComfyUI 未返回 PNG 图片")
    path = folder / f"{uuid.uuid4().hex}.png"
    path.write_bytes(image.content)
    path.with_suffix(".json").write_text(json.dumps({
        "subject": subject, "adjective": adjective, "english_subject": english,
        "prompt_id": job, "workflow": graph,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"url": storage.url(path), "english_subject": english}
