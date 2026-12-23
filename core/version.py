"""统一版本读取模块：优先读取 pyproject.toml 中的 [project].version。"""
import os
import re
import sys

DEFAULT_VERSION = "2.3.4"


def _candidate_pyproject_paths():
    paths = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            paths.append(os.path.join(meipass, "pyproject.toml"))
        paths.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "pyproject.toml"))
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths.append(os.path.join(project_root, "pyproject.toml"))
    return paths


def read_app_version(pyproject_path: str = None) -> str:
    """从 pyproject.toml 读取版本号，失败时回退到 DEFAULT_VERSION。"""
    candidates = [pyproject_path] if pyproject_path else _candidate_pyproject_paths()
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
            if match:
                return match.group(1).strip()
        except OSError:
            continue
    return DEFAULT_VERSION


APP_VERSION = read_app_version()
