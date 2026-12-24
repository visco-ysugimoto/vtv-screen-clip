"""画面キャプチャ結果の簡易妥当性チェック（プラットフォーム非依存）。"""

from __future__ import annotations

from PIL import Image


def image_mostly_blank(
    image: Image.Image,
    *,
    channel_threshold: int = 15,
    ratio: float = 0.92,
) -> bool:
    """PrintWindow 失敗時など、ほぼ真っ黒の画像を検出する。"""
    rgb = image.convert("RGB")
    total = rgb.size[0] * rgb.size[1]
    if total == 0:
        return True
    raw = rgb.tobytes()
    dark = 0
    for i in range(0, len(raw), 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        if r <= channel_threshold and g <= channel_threshold and b <= channel_threshold:
            dark += 1
    return dark / total >= ratio