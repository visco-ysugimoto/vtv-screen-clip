"""切り抜きアルゴリズムのユニットテスト（Windows 不要）。"""

from __future__ import annotations

import unittest

from PIL import Image

from PIL import Image

from vtv_clip.crop import crop_camera_image, find_camera_box


def _make_framed_image(
    width: int = 400,
    height: int = 300,
    margin: int = 40,
    canvas: tuple[int, int, int] = (128, 128, 128),
    fill: tuple[int, int, int] = (200, 50, 50),
) -> Image.Image:
    img = Image.new("RGB", (width, height), canvas)
    inner = Image.new("RGB", (width - 2 * margin, height - 2 * margin), fill)
    img.paste(inner, (margin, margin))
    return img


class CropTests(unittest.TestCase):
    def test_simple_gray_frame(self) -> None:
        img = _make_framed_image()
        box = find_camera_box(img)
        self.assertEqual(box, (40, 40, 359, 259))

    def test_crop_size(self) -> None:
        img = _make_framed_image()
        cropped = crop_camera_image(img)
        self.assertEqual(cropped.size, (320, 220))

    def test_large_screen_crop_stays_fast(self) -> None:
        img = Image.new("RGB", (1920, 1160), (112, 112, 112))
        inner = Image.new("RGB", (700, 600), (20, 40, 80))
        img.paste(inner, (640, 300))
        import time

        started = time.perf_counter()
        box = find_camera_box(img)
        elapsed = time.perf_counter() - started
        self.assertEqual(box, (640, 300, 1339, 899))
        self.assertLess(elapsed, 1.0)


if __name__ == "__main__":
    unittest.main()