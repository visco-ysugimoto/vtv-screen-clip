"""サムネイル用の画像リサイズ（GUI・テスト共有）。"""

from __future__ import annotations

from PIL import Image

# 履歴一覧は小さい表示のため LANCZOS より速い BILINEAR で十分。
THUMB_RESAMPLE = Image.Resampling.BILINEAR


def make_thumbnail(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    copy = image.convert("RGB")
    copy.thumbnail(size, THUMB_RESAMPLE)
    return copy