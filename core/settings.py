"""用户偏好设置持久化模块（自动适配源码 / EXE / Flet 移动端可写目录）。"""
import json
import os

from .history import HISTORY_DIR
from .translate import DEFAULT_TRANSLATION_OPTIONS

SETTINGS_FILE = os.path.join(HISTORY_DIR, "settings.json")

DEFAULT_SETTINGS = {
    "tone_style": "古韵",
    "theme_mode": "light",
    "mode": "to_aminoac",
    "max_history": 20,
    "options": dict(DEFAULT_TRANSLATION_OPTIONS),
    "tts_voice_id": None,
    "tts_rate": 160,
    "tts_reverse": True,
    "onboarding_completed": False,
}


def load_settings(path: str = None) -> dict:
    """加载用户偏好设置，缺失或损坏时回退至默认值。"""
    target = path or SETTINGS_FILE
    merged = dict(DEFAULT_SETTINGS)
    merged["options"] = dict(DEFAULT_TRANSLATION_OPTIONS)

    if not os.path.exists(target):
        return merged
    try:
        with open(target, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return merged
        for key in (
            "tone_style",
            "theme_mode",
            "mode",
            "max_history",
            "tts_voice_id",
            "tts_rate",
            "tts_reverse",
            "onboarding_completed",
        ):
            if key in raw:
                merged[key] = raw[key]
        if isinstance(raw.get("options"), dict):
            merged["options"].update(
                {k: bool(v) for k, v in raw["options"].items() if k in DEFAULT_TRANSLATION_OPTIONS}
            )
        # 基本边界保护
        if merged["theme_mode"] not in ("light", "dark"):
            merged["theme_mode"] = "light"
        if merged["mode"] not in ("to_aminoac", "to_pinyin"):
            merged["mode"] = "to_aminoac"
        try:
            merged["max_history"] = max(5, min(500, int(merged["max_history"])))
        except (TypeError, ValueError):
            merged["max_history"] = 20
        try:
            merged["tts_rate"] = max(100, min(260, int(merged["tts_rate"])))
        except (TypeError, ValueError):
            merged["tts_rate"] = 160
        merged["tts_reverse"] = bool(merged["tts_reverse"])
        merged["onboarding_completed"] = bool(merged["onboarding_completed"])
    except Exception:
        pass
    return merged


def save_settings(settings: dict, path: str = None) -> str:
    """持久化用户偏好设置到 JSON 文件。"""
    target = path or SETTINGS_FILE
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
    return target
