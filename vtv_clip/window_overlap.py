"""VTV ウィンドウ矩形と重なる、一時的に隠す対象の HWND を選ぶ（テスト可能）。"""

from __future__ import annotations

from typing import Sequence

# EnumWindows の1件: (hwnd, title, left, top, right, bottom)
WindowInfo = tuple[int, str, int, int, int, int]

VTV_TITLE_PREFIX = "VTV-9000"
SKIP_TITLES = frozenset({"Program Manager"})


def rects_intersect(
    a_left: int,
    a_top: int,
    a_right: int,
    a_bottom: int,
    b_left: int,
    b_top: int,
    b_right: int,
    b_bottom: int,
) -> bool:
    return b_left < a_right and b_right > a_left and b_top < a_bottom and b_bottom > a_top


def overlapping_window_hwnds(
    vtv_hwnd: int,
    vtv_left: int,
    vtv_top: int,
    vtv_right: int,
    vtv_bottom: int,
    windows: Sequence[WindowInfo],
) -> list[int]:
    """VTV 矩形と交差する可視窓の HWND。VTV 自身と Program Manager は除く。

    VTV より大きい手前の窓も含める（撮影の一瞬だけ隠す対象）。
    """
    overlaps: list[int] = []
    for hwnd, title, ole, oto, ori, obo in windows:
        if hwnd == vtv_hwnd or title in SKIP_TITLES:
            continue
        if rects_intersect(vtv_left, vtv_top, vtv_right, vtv_bottom, ole, oto, ori, obo):
            overlaps.append(hwnd)
    return overlaps