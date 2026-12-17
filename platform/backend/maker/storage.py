import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import BASE_DIR, GENERATED_DIR

PREFIX = "/static/generated/"


def checked(root: Path, name: str) -> Path:
    if not name or ":" in name or "\\" in name or ".." in Path(name).parts:
        raise ValueError("无效的文件路径")
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("文件路径超出生成目录")
    return path


def subject_dir(english: str) -> Path:
    english = english.lower()
    name = re.sub(r"[^a-z0-9]+", "-", english).strip("-")[:100].rstrip("-")
    if not name:
        raise ValueError("主体英文名称无效，请换一个主体描述")
    # Windows reserves these names even when used as directory names.
    if name in {"con", "prn", "aux", "nul", *{f"com{i}" for i in range(1, 10)}, *{f"lpt{i}" for i in range(1, 10)}}:
        name = f"subject-{name}"

    day = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    folder = checked(GENERATED_DIR, f"{day}/{name}")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def url(path: Path) -> str:
    return PREFIX + path.relative_to(GENERATED_DIR).as_posix()


def find(name: str) -> Path:
    for root in (GENERATED_DIR, BASE_DIR / "static/generated"):
        path = checked(root, name)
        if path.is_file():
            return path
        if Path(name).name == name:
            for folder in sorted(root.glob("????-??-??"), reverse=True):
                archived = checked(root, f"{folder.name}/{name}")
                if archived.is_file():
                    return archived
    raise FileNotFoundError("找不到生成文件")


def source_image(value: str) -> Path:
    name = value.removeprefix("/static/")
    if name.startswith("generated/"):
        path = find(name[10:])
    else:
        path = checked(BASE_DIR / "static", name)
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise ValueError("仅支持本地图片")
    if not path.is_file():
        raise FileNotFoundError("找不到图片文件")
    return path
