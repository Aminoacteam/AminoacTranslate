import json
import os
import sys
from datetime import datetime


def _resolve_history_dir() -> str:
    """解析历史记录目录：移动端使用 Flet 应用数据目录，打包 EXE 使用 exe 同级目录，源码使用项目根目录。"""
    app_storage = os.environ.get("FLET_APP_STORAGE_DATA")
    if app_storage:
        return app_storage
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "output")
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, "output")


HISTORY_DIR = _resolve_history_dir()
HISTORY_FILE = os.path.join(HISTORY_DIR, "translation_history.json")


class HistoryRecord:
    def __init__(self, input: str, output: str, style, timestamp: str = None):
        self.timestamp = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.input = input or ""
        self.output = output or ""
        # accept a ToneStyle or a plain string
        self.style = style.name if hasattr(style, "name") else str(style)


def save_history(history_records):
    """保存历史记录到文件。"""
    os.makedirs(HISTORY_DIR, exist_ok=True)
    data = [
        {
            "timestamp": r.timestamp,
            "input": r.input,
            "output": r.output,
            "style": r.style,
        }
        for r in history_records
    ]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_history():
    """从文件加载历史记录，保留原始时间戳并容忍损坏数据。"""
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        return [
            HistoryRecord(
                item.get("input", ""),
                item.get("output", ""),
                item.get("style", ""),
                timestamp=item.get("timestamp"),
            )
            for item in data
            if isinstance(item, dict)
        ]
    except Exception:
        return []
