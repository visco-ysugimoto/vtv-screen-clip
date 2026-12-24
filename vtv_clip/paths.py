from __future__ import annotations

import sys
from pathlib import Path


def app_dir() -> Path:
    """実行ファイル、またはスクリプトがあるフォルダ。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def history_dir() -> Path:
    """切り抜き履歴の保存先（アプリフォルダ内）。"""
    return app_dir() / "clip_history"


def load_hotkey(default: str) -> str:
    """同じフォルダの hotkey.txt があれば、そのショートカットを使う。"""
    path = app_dir() / "hotkey.txt"
    if not path.is_file():
        return default
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            return text
    return default


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}