"""フォルダ内画像一覧のユニットテスト。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from vtv_clip.workflow import clip_from_image, iter_folder_images
from vtv_clip.history import HistoryStore
from tests.test_crop import _make_framed_image


class FolderBatchTests(unittest.TestCase):
    def test_iter_and_batch_clip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "inputs"
            folder.mkdir()
            hist = HistoryStore(Path(tmp) / "history")
            for name in ("a.png", "b.jpg", "note.txt"):
                path = folder / name
                if name.endswith(".txt"):
                    path.write_text("x", encoding="utf-8")
                else:
                    _make_framed_image().save(path)
            paths = iter_folder_images(folder)
            self.assertEqual(len(paths), 2)
            for path in paths:
                with Image.open(path) as source:
                    clip_from_image(source, hist, to_clipboard=False, source=path.name)
            self.assertEqual(len(hist.list_entries()), 2)


if __name__ == "__main__":
    unittest.main()