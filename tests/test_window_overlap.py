"""VTV 撮影範囲の最前面窓から順に隠す判定。"""

from __future__ import annotations

import unittest

from vtv_clip.window_overlap import (
    belongs_to_vtv_surface,
    find_obscuring_top_level,
    overlapping_window_hwnds,
    plan_hide_order,
    rects_intersect,
    sample_points_in_rect,
)


class WindowOverlapTests(unittest.TestCase):
    VTV = 1

    def test_rects_intersect(self) -> None:
        self.assertTrue(rects_intersect(0, 0, 100, 100, 50, 50, 200, 200))
        self.assertFalse(rects_intersect(0, 0, 100, 100, 200, 0, 300, 100))

    def test_small_overlap_included(self) -> None:
        vtv = (1, "VTV-9000", 0, 0, 800, 600)
        small = (2, "メモ帳", 100, 100, 400, 400)
        result = overlapping_window_hwnds(1, 0, 0, 800, 600, [vtv, small])
        self.assertEqual(result, [2])

    def test_larger_than_vtv_overlap_included(self) -> None:
        vtv = (1, "VTV-9000", 100, 100, 900, 700)
        big = (3, "大きいアプリ", 0, 0, 1920, 1080)
        result = overlapping_window_hwnds(1, 100, 100, 900, 700, [vtv, big])
        self.assertEqual(result, [3])

    def test_belongs_owner_chain(self) -> None:
        owners = {10: 1, 11: 10}

        def owner_of(h: int) -> int:
            return owners.get(h, 0)

        self.assertTrue(
            belongs_to_vtv_surface(
                11,
                self.VTV,
                title_of=lambda _h: "",
                root_of=lambda h: h,
                owner_of=owner_of,
            )
        )

    def test_belongs_data_monitor_title_with_owner(self) -> None:
        owners = {20: 1}

        def owner_of(h: int) -> int:
            return owners.get(h, 0)

        self.assertTrue(
            belongs_to_vtv_surface(
                20,
                self.VTV,
                title_of=lambda _h: "データモニタ 1",
                root_of=lambda h: h,
                owner_of=owner_of,
            )
        )

    def test_sumatra_not_vtv(self) -> None:
        self.assertFalse(
            belongs_to_vtv_surface(
                99,
                self.VTV,
                title_of=lambda _h: "document.pdf - SumatraPDF",
                root_of=lambda h: h,
                owner_of=lambda _h: 0,
            )
        )

    def test_titleless_obscurer_hidden_iteratively(self) -> None:
        """隠した窓は次の WindowFromPoint に現れない想定で複数枚を順に隠す。"""
        class HitSim:
            def __init__(self, vtv_hwnd: int) -> None:
                self._vtv = vtv_hwnd
                self._gone: set[int] = set()

            def __call__(self, _x: int, _y: int) -> int:
                for hwnd in (50, 60):
                    if hwnd not in self._gone:
                        return hwnd
                return self._vtv

            def hide(self, hwnd: int) -> None:
                self._gone.add(hwnd)

        hit = HitSim(self.VTV)
        points = sample_points_in_rect(0, 0, 800, 600)
        order: list[int] = []
        for _ in range(10):
            next_hwnd = find_obscuring_top_level(
                self.VTV,
                0,
                0,
                800,
                600,
                points,
                hit,
                title_of=lambda h: "" if h != self.VTV else "VTV-9000",
                root_of=lambda h: h,
                owner_of=lambda _h: 0,
                already_hidden=set(order),
            )
            if next_hwnd is None:
                break
            order.append(next_hwnd)
            hit.hide(next_hwnd)
        self.assertEqual(order, [50, 60])

    def test_hide_until_vtv_visible(self) -> None:
        hidden_plan: list[int] = []

        def hit_top(_x: int, _y: int) -> int:
            if 70 not in hidden_plan:
                return 70
            return self.VTV

        def run_plan() -> list[int]:
            return plan_hide_order(
                self.VTV,
                0,
                0,
                400,
                300,
                hit_top,
                title_of=lambda h: {1: "VTV-9000", 70: "Grok"}.get(h, ""),
                root_of=lambda h: h,
                owner_of=lambda _h: 0,
            )

        order = run_plan()
        hidden_plan.extend(order)
        self.assertEqual(order, [70])

    def test_sample_points_nonempty(self) -> None:
        points = sample_points_in_rect(0, 0, 1000, 800)
        self.assertGreaterEqual(len(points), 5)
        for x, y in points:
            self.assertTrue(0 <= x <= 1000)
            self.assertTrue(0 <= y <= 800)


if __name__ == "__main__":
    unittest.main()