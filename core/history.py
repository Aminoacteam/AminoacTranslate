import json
import os
import sys
from datetime import datetime

# 打包为可执行文件时将历史记录写入 exe 同级目录，源码运行时写入项目根目录
if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_DIR = os.path.join(PROJECT_ROOT, "output")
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
