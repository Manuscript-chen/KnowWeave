"""全局配置：数据目录、笔记库路径、设置读写。"""
from __future__ import annotations

import json
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
APP_VERSION = "0.4.0"

_ensured_dirs: set[str] = set()


def _ensure_dir(p: Path) -> Path:
    """同一目录只 mkdir 一次（热路径上反复 mkdir 是一次多余的文件系统系统调用）。"""
    key = str(p)
    if key not in _ensured_dirs:
        p.mkdir(parents=True, exist_ok=True)
        _ensured_dirs.add(key)
    return p


def data_dir() -> Path:
    return _ensure_dir(Path(os.environ.get("KW_DATA", BACKEND_DIR / "data")))


def db_path() -> Path:
    return data_dir() / "kw.sqlite"


def vault_dir() -> Path:
    """笔记库目录（Obsidian 兼容）。可通过设置 vault_path 或环境变量 KW_VAULT 修改。"""
    env = os.environ.get("KW_VAULT")
    if env:
        p = Path(env)
    else:
        from .db import get_setting  # 延迟导入，避免循环
        custom = get_setting("vault_path")
        p = Path(custom) if custom else data_dir() / "vault"
    return _ensure_dir(p)


def frontend_dir() -> Path:
    return PROJECT_DIR / "frontend"


def skills_dir() -> Path:
    return _ensure_dir(data_dir() / "skills")


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default
