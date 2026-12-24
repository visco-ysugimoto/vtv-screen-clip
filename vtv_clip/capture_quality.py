"""画面キャプチャ結果の簡易妥当性チェック（プラットフォーム非依存）。"""

from __future__ import annotations

from PIL import Image

# 全面走査は大きな画面で数百ミリ秒かかる。判定は間引いた画素で行う。
_MAX_SAMPLES = 24000


def image_mostly_blank(
    image: Image.Image,
    *,
    channel_threshold: int = 15,
    ratio: float = 0.92,
) -> bool:
    """PrintWindow 失敗時など、ほぼ真っ黒の画像を検出する。"""
    rgb = image.convert("RGB")
    width, height = rgb.size
    total_pixels = width * height
    if total_pixels == 0:
        return True

    step = 1
    if total_pixels > _MAX_SAMPLES:
        step = max(1, int((total_pixels / _MAX_SAMPLES) ** 0.5))

    pixels = rgb.load()
    dark = 0
    total = 0
    for y in range(0, height, step):
        for x in range(0, width, step):
            red, green, blue = pixels[x, y]
            total += 1
            if (
                red <= channel_threshold
                and green <= channel_threshold
                and blue <= channel_threshold
            ):
                dark += 1
    return dark / total >= ratio
