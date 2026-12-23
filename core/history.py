import csv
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
    def __init__(
        self,
        input: str,
        output: str,
        style,
        timestamp: str = None,
        pinned: bool = False,
    ):
        self.timestamp = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.input = input or ""
        self.output = output or ""
        # accept a ToneStyle or a plain string
        self.style = style.name if hasattr(style, "name") else str(style)
        self.pinned = bool(pinned)


def prune_history(history_records, max_history: int):
    """保留所有置顶记录，仅对未置顶记录按上限裁剪；返回值中置顶记录排在最前。"""
    pinned = [r for r in history_records if r.pinned]
    unpinned = [r for r in history_records if not r.pinned]
    return pinned + unpinned[: max(0, int(max_history))]


def save_history(history_records):
    """保存历史记录到文件。"""
    os.makedirs(HISTORY_DIR, exist_ok=True)
    data = [
        {
            "timestamp": r.timestamp,
            "input": r.input,
            "output": r.output,
            "style": r.style,
            "pinned": bool(r.pinned),
        }
        for r in history_records
    ]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_history():
    """从文件加载历史记录，保留原始时间戳与置顶状态并容忍损坏数据。"""
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        records = [
            HistoryRecord(
                item.get("input", ""),
                item.get("output", ""),
                item.get("style", ""),
                timestamp=item.get("timestamp"),
                pinned=item.get("pinned", False),
            )
            for item in data
            if isinstance(item, dict)
        ]
        # 确保置顶记录排在前面
        return [r for r in records if r.pinned] + [r for r in records if not r.pinned]
    except Exception:
        return []


def export_history(history_records, output_path: str):
    """导出历史记录为 JSON、CSV（UTF-8-SIG 兼容 Excel）或纯文本 TXT。"""
    ext = os.path.splitext(output_path)[1].lower()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    if ext == ".json":
        data = [
            {
                "timestamp": r.timestamp,
                "style": r.style,
                "input": r.input,
                "output": r.output,
            }
            for r in history_records
        ]
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    elif ext == ".csv":
        with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["时间", "风格", "原文", "译文"])
            for r in history_records:
                writer.writerow([r.timestamp, r.style, r.input, r.output])
    else:
        lines = []
        for r in history_records:
            lines.append(f"[{r.timestamp}] ({r.style})\n原文：{r.input}\n译文：{r.output}")
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n\n---\n\n".join(lines) + ("\n" if lines else ""))
