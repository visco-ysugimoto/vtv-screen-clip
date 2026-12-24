"""履歴保存のユニットテスト。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from vtv_clip.crop import crop_camera_image
from vtv_clip.history import HistoryStore
from vtv_clip.platform_stub import copy_image_to_clipboard, get_last_clipboard_image


class HistoryTests(unittest.TestCase):
    def test_add_list_and_clipboard_stub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(Path(tmp))
            img = Image.new("RGB", (80, 60), (255, 0, 0))
            entry = store.add_cropped(img, source="test")
            entries = store.list_entries()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].id, entry.id)
            loaded = store.load_image(entry)
            self.assertEqual(loaded.size, (80, 60))
            copy_image_to_clipboard(loaded)
            clip = get_last_clipboard_image()
            self.assertIsNotNone(clip)
            assert clip is not None
            self.assertEqual(clip.size, (80, 60))

    def test_crop_and_record_via_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(Path(tmp))
            from tests.test_crop import _make_framed_image

            cropped = crop_camera_image(_make_framed_image())
            store.add_cropped(cropped, source="crop-test")
            self.assertEqual(len(store.list_entries()), 1)
            self.assertEqual(store.list_entries()[0].width, cropped.size[0])

    def test_clear_removes_images_and_empties_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = HistoryStore(root)
            store.add_cropped(Image.new("RGB", (40, 30), (0, 128, 255)), source="test")
            store.add_cropped(Image.new("RGB", (20, 10), (255, 128, 0)), source="test")
            self.assertEqual(len(store.list_entries()), 2)
            store.clear()
            self.assertEqual(store.list_entries(), [])
            self.assertEqual(json.loads(store.index_path.read_text(encoding="utf-8")), [])
            self.assertEqual(list(root.glob("*.png")), [])


if __name__ == "__main__":
    unittest.main()