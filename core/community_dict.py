"""社区词库（GitHub 静态 JSON + Issue 投稿入口），纯标准库实现。"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .translate import CUSTOM_TRANSLATION_DICT, load_custom_dict, save_custom_dict

DEFAULT_COMMUNITY_BASE_URL = (
    "https://raw.githubusercontent.com/Aminoacteam/AminoacTranslate/main/dicts/"
)
DICT_SUBMISSION_URL = (
    "https://github.com/Aminoacteam/AminoacTranslate/issues/new?template=dict_submission.yml"
)


def _validate_pack_filename(file_name: str) -> str:
    """防止路径穿越，仅允许同级 .json 文件名。"""
    clean = (file_name or "").strip()
    if (
        not clean
        or "/" in clean
        or "\\" in clean
        or ".." in clean
        or not clean.lower().endswith(".json")
    ):
        raise ValueError(f"非法的词库文件名: {file_name}")
    return clean


def _fetch_json(url: str, timeout: int = 8):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "AminoacTranslate-Client"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
        return json.loads(raw)
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接社区词库（请检查网络）：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"社区词库 JSON 解析失败：{exc}") from exc


def fetch_community_index(base_url: str = DEFAULT_COMMUNITY_BASE_URL, timeout: int = 8):
    """获取社区词库索引列表（packs）。"""
    url = urllib.parse.urljoin(base_url.rstrip("/") + "/", "index.json")
    data = _fetch_json(url, timeout=timeout)
    if not isinstance(data, dict) or not isinstance(data.get("packs"), list):
        raise RuntimeError("社区词库索引格式无效")
    return [pack for pack in data["packs"] if isinstance(pack, dict) and pack.get("file")]


def fetch_community_dict(
    file_name: str, base_url: str = DEFAULT_COMMUNITY_BASE_URL, timeout: int = 8
) -> dict:
    """拉取单个社区词库 JSON 并返回清洗后的字典。"""
    safe_name = _validate_pack_filename(file_name)
    url = urllib.parse.urljoin(base_url.rstrip("/") + "/", safe_name)
    data = _fetch_json(url, timeout=timeout)
    if not isinstance(data, dict):
        raise RuntimeError("社区词库文件格式无效（应为 JSON 对象）")
    return {str(k).strip(): str(v).strip() for k, v in data.items() if str(k).strip()}


def merge_community_dict_entries(entries: dict, target_path: str = None) -> dict:
    """将社区词条合并到本地词典并立即持久化生效。"""
    base = (
        dict(CUSTOM_TRANSLATION_DICT)
        if target_path is None
        else load_custom_dict(target_path)
    )
    for k, v in entries.items():
        key = str(k).strip()
        if key:
            base[key] = str(v).strip()
    save_custom_dict(base, file_path=target_path)
    return base


def load_local_community_index(dicts_dir: str = None) -> list:
    """读取仓库本地 dicts/index.json（用于校验或离线预览）。"""
    if dicts_dir is None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dicts_dir = os.path.join(project_root, "dicts")
    idx_path = os.path.join(dicts_dir, "index.json")
    if not os.path.exists(idx_path):
        return []
    with open(idx_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("packs", []) if isinstance(data, dict) else []
