import logging
import re
from typing import Any

from .config import COMFYUI_CHECKPOINT, COMFYUI_WIDTH, COMFYUI_HEIGHT


def translate(text: str) -> str:
    """中文提示词转英文。

    优先走本地离线词典（确定、最快），词典未覆盖的词交给本地翻译模型
    （Helsinki opus-mt，完全离线）；本地模型也失败时才抛错。
    绝不把中文原文静默喂给 SDXL 的英文 CLIP（否则会因 CLIP 不懂中文
    而产生语义错乱，如「椅子」生成「摩托车」）。
    """
    from .translation_dictionary import translate_zh_to_en

    if not re.search(r'[一-鿿]', text):
        return text

    # 1) 本地词典优先（快、确定）
    dict_translated = translate_zh_to_en(text)
    if not re.search(r'[一-鿿]', dict_translated):
        logging.info("Dict translated prompt: %s -> %s", text, dict_translated)
        return dict_translated

    # 2) 残留中文（词典未覆盖），交给本地翻译模型
    try:
        from .local_translator import translate_zh_to_en as local_translate
        result = local_translate(text)
        logging.info("Local model translated prompt: %s -> %s", text, result)
        return result
    except Exception as exc:
        # 3) 本地模型也失败：明确抛错，拒绝用中文喂 CLIP
        logging.error("Local translation failed for: %s (%s)", text, exc)
        raise RuntimeError(
            f"提示词翻译失败，请改用英文输入或换个说法：{text}"
        ) from exc


# ── ComfyUI 工作流 ──────────────────────────────────────────

def build_workflow(subject: str, adjective: str, seed: int, *, english_subject: str | None = None) -> dict[str, dict[str, Any]]:
    """SDXL txt2img workflow — 主体高权重 (1.4)、形容词低权重 (1.1)，减少语义误判。

    主体与修饰分开喂给 CLIP，模型先锁定「物体是什么」，再叠加「长什么样」，
    避免一整句话被整体打包导致主体不突出或形容词被误读为额外物体。
    """
    subject_en = english_subject if english_subject is not None else translate(subject)
    subject_part = f"({subject_en}:1.4)"

    adjective_en = translate(adjective).strip() if adjective else ""
    adjective_part = f", ({adjective_en}:1.1)" if adjective_en else ""

    # 检测是否为「拟人 / 角色 / 动作」类请求：
    # 这类需求需要人物特征（脸、手、脚），不能用压制人物的负向词，
    # 否则会把「拟人香蕉」强行拉回「普通香蕉」。
    character_hint = ("anthropomorphic", "character", "dancing", "cartoon",
                      "anime", "figurine", "mascot", "smiling", "cute")
    is_character = any(k in adjective_en.lower() for k in character_hint)

    # 不放否定语在正向 prompt 中；去掉 "studio product photography"
    # — 对小物件有偏见，大型/复杂物体生成不准
    positive = (
        subject_part + adjective_part + ", "
        "professional photograph, centered, full view, "
        "clean background, high detail"
    )
    # 拟人/角色请求：保留通用质量负向词，但移除压制人物的词（people/faces/hands/fingers）
    if is_character:
        negative = (
            "text, watermark, logo, signature, letters, numbers, "
            "multiple objects, clutter, messy, crowded, "
            "cropped, blurry, low quality, deformed, distorted, ugly"
        )
    else:
        negative = (
            "text, watermark, logo, signature, letters, numbers, "
            "people, hands, fingers, faces, "
            "multiple objects, clutter, messy, crowded, "
            "cropped, blurry, low quality, deformed, distorted, ugly"
        )
    # DPM++ 2M Karras 对 SDXL 语义遵循度更好
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": COMFYUI_CHECKPOINT}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["4", 1]}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": COMFYUI_WIDTH, "height": COMFYUI_HEIGHT, "batch_size": 1}},
        "3": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": 30, "cfg": 8.0, "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": 1.0, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "3d_maker", "images": ["8", 0]}},
    }
