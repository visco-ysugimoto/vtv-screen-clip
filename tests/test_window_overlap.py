"""VTV 矩形と重なる窓の選定（大きい手前窓を含む）。"""

from __future__ import annotations

import unittest

from vtv_clip.window_overlap import overlapping_window_hwnds, rects_intersect


class WindowOverlapTests(unittest.TestCase):
    def test_rects_intersect(self) -> None:
        self.assertTrue(rects_intersect(0, 0, 100, 100, 50, 50, 200, 200))
        self.assertFalse(rects_intersect(0, 0, 100, 100, 200, 0, 300, 100))

    def test_small_overlap_included(self) -> None:
        vtv = (1, "VTV-9000", 0, 0, 800, 600)
        small = (2, "メモ帳", 100, 100, 400, 400)
        windows = [vtv, small]
        result = overlapping_window_hwnds(1, 0, 0, 800, 600, windows)
        self.assertEqual(result, [2])

    def test_larger_than_vtv_overlap_included(self) -> None:
        """旧実装は 90% より大きい窓を除外していた。"""
        vtv = (1, "VTV-9000", 100, 100, 900, 700)
        big = (3, "大きいアプリ", 0, 0, 1920, 1080)
        windows = [vtv, big]
        result = overlapping_window_hwnds(1, 100, 100, 900, 700, windows)
        self.assertEqual(result, [3])

    def test_non_overlapping_excluded(self) -> None:
        vtv = (1, "VTV-9000", 0, 0, 800, 600)
        aside = (4, "別窓", 900, 0, 1200, 400)
        windows = [vtv, aside]
        result = overlapping_window_hwnds(1, 0, 0, 800, 600, windows)
        self.assertEqual(result, [])

    def test_program_manager_skipped(self) -> None:
        vtv = (1, "VTV-9000", 0, 0, 800, 600)
        pm = (5, "Program Manager", 0, 0, 1920, 1080)
        windows = [vtv, pm]
        result = overlapping_window_hwnds(1, 0, 0, 800, 600, windows)
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()