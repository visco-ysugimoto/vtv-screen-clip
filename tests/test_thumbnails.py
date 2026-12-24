"""サムネイル生成。"""

from __future__ import annotations

import unittest

from PIL import Image

from vtv_clip.thumbnails import make_thumbnail


class ThumbnailTests(unittest.TestCase):
    def test_shrinks_to_fit(self) -> None:
        img = Image.new("RGB", (640, 480), (10, 20, 30))
        out = make_thumbnail(img, (160, 120))
        self.assertLessEqual(out.size[0], 160)
        self.assertLessEqual(out.size[1], 120)


if __name__ == "__main__":
    unittest.main()