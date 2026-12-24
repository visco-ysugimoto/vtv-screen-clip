"""キャプチャ画像の妥当性チェック。"""

from __future__ import annotations

import unittest

from PIL import Image

from vtv_clip.capture_quality import image_mostly_blank


class CaptureQualityTests(unittest.TestCase):
    def test_detects_mostly_black(self) -> None:
        img = Image.new("RGB", (100, 100), (0, 0, 0))
        self.assertTrue(image_mostly_blank(img))

    def test_content_not_blank(self) -> None:
        img = Image.new("RGB", (100, 100), (128, 128, 128))
        self.assertFalse(image_mostly_blank(img))

    def test_large_black_frame_is_blank(self) -> None:
        img = Image.new("RGB", (1920, 1160), (0, 0, 0))
        self.assertTrue(image_mostly_blank(img))


if __name__ == "__main__":
    unittest.main()