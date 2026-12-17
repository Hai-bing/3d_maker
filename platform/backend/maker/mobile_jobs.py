"""Durable iOS jobs for the single-process local server."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from threading import Lock
from uuid import UUID, uuid4

from flask import request

from . import comfyui_service, config, images, models, storage


def bounds(path):
    import numpy as np

    # Trimesh exports binary STL: 80-byte header, count, then 50 bytes per face.
    with path.open("rb") as stream:
        stream.seek(80)
        count = int.from_bytes(stream.read(4), "little")
    if not count or path.stat().st_size != 84 + count * 50:
        raise ValueError("STL 数据不完整")
    dtype = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])
    faces = np.memmap(path, dtype=dtype, offset=84, mode="r")
    points = faces["vertices"]
    spans = points.max(axis=(0, 1)) - points.min(axis=(0, 1))
    if not np.isfinite(spans).all():
        raise ValueError("STL 坐标无效")
    return dict(width_mm=float(spans[0]), depth_mm=float(spans[1]),
                height_mm=float(spans[2]), triangles=count)


def publish(path):
    folder = config.BASE_DIR / "static/generated"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / path.name
    if path == target:
        return
    temp = folder / (uuid4().hex + ".part")
    try:
        try:
            temp.hardlink_to(path)
        except OSError:
            shutil.copy2(path, temp)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def parse(body):
    if not isinstance(body, dict) or not isinstance(body.get("id"), str):
        raise ValueError("需要 UUID")
    key = str(UUID(body["id"]))
    kind, data = body.get("kind"), body.get("input")
    if kind not in ("stl", "image", "model") or not isinstance(data, dict):
        raise ValueError("任务类型或输入无效")
    if len(data) > 32 or any(len(k) > 2000 or not isinstance(v, str) or len(v) > 2000
                             for k, v in data.items()):
        raise ValueError("输入字段必须为不超过 2000 字符的字符串")
    prompt = data.get("prompt", "").strip() or data.get("subject", "").strip()
    if not prompt or (kind == "model" and not data.get("image_url", "").strip()):
        raise ValueError("缺少描述或图片路径")
    for field in ("steps", "octree_resolution", "seed"):
        if data.get(field):
            int(data[field])
    return key, kind, data


class Queue:
    def __init__(self, folder, gpu):
        folder.mkdir(parents=True, exist_ok=True)
        self.db = folder / "jobs.sqlite3"
        self.gpu = gpu
        self.pool = ThreadPoolExecutor(max_workers=1)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, payload TEXT, status TEXT, response TEXT)""")
            for key, in db.execute("SELECT id FROM jobs WHERE status IN ('queued','running')").fetchall():
                self.update(key, "failed", "服务已重启，请重新生成", error="服务已重启，请重新生成")

    def update(self, key, stage, label, result=None, error=None):
        status = {"completed": "succeeded", "failed": "failed"}.get(stage, "running")
        job = dict(id=key, status=status, stage=stage, stage_label=label, result=result, error=error)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE jobs SET status=?, response=? WHERE id=?",
                       (status, json.dumps(job), key))

    def get(self, key):
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT response FROM jobs WHERE id=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def submit(self, key, kind, data):
        payload = json.dumps([kind, data], sort_keys=True)
        job = dict(id=key, status="queued", stage="queued", stage_label="已进入电脑队列…",
                   result=None, error=None)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT payload,response FROM jobs WHERE id=?", (key,)).fetchone()
            if old:
                if old[0] != payload:
                    return {"success": False, "error": "任务 ID 已被使用"}, 409
                return {"success": True, "job": json.loads(old[1])}, 200
            if db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0] >= 8:
                return {"success": False, "error": "队列已满"}, 429
            db.execute("INSERT INTO jobs VALUES (?,?,?,?)", (key, payload, "queued", json.dumps(job)))
        self.pool.submit(self.run, key, kind, data)
        return {"success": True, "job": job}, 202

    def run(self, key, kind, data):
        try:
            with self.gpu:
                result = self.generate(key, kind, data)
            self.update(key, "completed", "图片已生成" if kind == "image" else "3D模型 已生成完成", result)
        except Exception as exc:
            logging.exception("Mobile generation failed: %s", key)
            self.update(key, "failed", "生成失败", error=str(exc) or "生成失败")

    def generate(self, key, kind, data):
        prompt = data.get("prompt", "").strip() or data["subject"].strip()
        def number(name):
            return int(data[name]) if data.get(name) else None

        if kind != "model":
            self.update(key, "synthesizing_2d", "正在理解创意并构建造型参考…")
            comfyui_service.ensure_comfyui(config.COMFYUI_URL)
            image = images.generate(prompt, data.get("adjective", ""), seed=number("seed"))
            if kind == "image":
                return image
            url = image["url"]
        else:
            url = data["image_url"].strip()
        self.update(key, "sculpting_stl", "正在生成 3D模型…")
        result = models.generate(prompt, url, steps=number("steps"),
                                 octree_resolution=number("octree_resolution"),
                                 stl_only=kind == "stl")
        path = storage.find(result["stl_url"].removeprefix(storage.PREFIX))
        result["bounds"] = bounds(path)
        result["url"] = None
        publish(path)
        return result


def gpu_status():
    slicer = next((s for s in (os.getenv("SLICER_BIN"), "OrcaSlicer", "prusa-slicer", "bambu-studio")
                   if s and shutil.which(s)), None)
    gpu = dict(available=False, name="", memory_used_mb=0, memory_total_mb=0,
               temperature_c=0, utilization_percent=0, slicer_available=bool(slicer),
               slicer_name=Path(slicer).stem if slicer else "")
    try:
        output = subprocess.check_output([
            "nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu,utilization.gpu",
            "--format=csv,noheader,nounits"], text=True, timeout=5)
        name, used, total, temp, load = next(csv.reader(output.splitlines()))
        gpu.update(available=True, name=name, memory_used_mb=int(used), memory_total_mb=int(total),
                   temperature_c=int(temp), utilization_percent=int(load))
    except (OSError, subprocess.SubprocessError, ValueError, StopIteration):
        pass
    return {"success": True, "gpu": gpu}


def register(app, gpu, folder):
    init = Lock()

    def queue():
        with init:
            if "mobile_queue" not in app.extensions:
                app.extensions["mobile_queue"] = Queue(folder, gpu)
            return app.extensions["mobile_queue"]

    app.extensions["init_mobile_queue"] = queue

    @app.post("/api/jobs")
    def submit():
        if request.content_length and request.content_length > 262144:
            return {"success": False, "error": "请求过大"}, 413
        try:
            args = parse(request.get_json(silent=True))
        except ValueError as exc:
            return {"success": False, "error": str(exc)}, 400
        return queue().submit(*args)

    @app.get("/api/jobs/<uuid:job_id>")
    def get_job(job_id):
        job = queue().get(str(job_id))
        if not job:
            return {"success": False, "error": "找不到任务"}, 404
        return {"success": True, "job": job}

    app.add_url_rule("/api/system/gpu", view_func=gpu_status)
