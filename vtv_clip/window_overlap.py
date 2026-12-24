"""VTV 撮影範囲を覆う窓の判定（テスト可能なロジック）。"""

from __future__ import annotations

from typing import Callable, Sequence

# EnumWindows の1件: (hwnd, title, left, top, right, bottom)
WindowInfo = tuple[int, str, int, int, int, int]

VTV_TITLE_PREFIX = "VTV-9000"
SKIP_TITLES = frozenset({"Program Manager"})
# VTV が所有するカメラ／データモニタ表示（タイトルに含まれる語）
VTV_CAMERA_TITLE_KEYWORDS = ("データモニタ", "DataMonitor", "カメラ")

TitleOf = Callable[[int], str]
RootOf = Callable[[int], int]
OwnerOf = Callable[[int], int]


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


def sample_points_in_rect(
    left: int,
    top: int,
    right: int,
    bottom: int,
    *,
    inset: int = 24,
) -> list[tuple[int, int]]:
    """撮影矩形内の代表点（中央・辺・隅）。最前面判定に使う。"""
    width = right - left
    height = bottom - top
    margin = min(inset, max(4, width // 20), max(4, height // 20))
    x0, x1 = left + margin, right - margin
    y0, y1 = top + margin, bottom - margin
    if x1 <= x0:
        x0 = x1 = (left + right) // 2
    if y1 <= y0:
        y0 = y1 = (top + bottom) // 2
    cx, cy = (left + right) // 2, (top + bottom) // 2
    points = [
        (cx, cy),
        (x0, y0),
        (x1, y0),
        (x0, y1),
        (x1, y1),
        (cx, y0),
        (cx, y1),
        (x0, cy),
        (x1, cy),
    ]
    seen: set[tuple[int, int]] = set()
    unique: list[tuple[int, int]] = []
    for point in points:
        if point not in seen:
            seen.add(point)
            unique.append(point)
    return unique


def belongs_to_vtv_surface(
    hwnd: int,
    vtv_hwnd: int,
    *,
    title_of: TitleOf,
    root_of: RootOf,
    owner_of: OwnerOf,
) -> bool:
    """VTV 本体・子窓・所有するカメラ／データモニタ表示。これらは隠さない。"""
    if hwnd == 0 or hwnd == vtv_hwnd:
        return True
    if root_of(hwnd) == vtv_hwnd:
        return True
    owner = owner_of(hwnd)
    while owner:
        if owner == vtv_hwnd:
            return True
        owner = owner_of(owner)
    title = title_of(hwnd)
    if title.startswith(VTV_TITLE_PREFIX):
        return True
    if any(keyword in title for keyword in VTV_CAMERA_TITLE_KEYWORDS):
        owner = owner_of(hwnd)
        while owner:
            if owner == vtv_hwnd:
                return True
            owner = owner_of(owner)
    return False


def find_obscuring_top_level(
    vtv_hwnd: int,
    vtv_left: int,
    vtv_top: int,
    vtv_right: int,
    vtv_bottom: int,
    sample_points: Sequence[tuple[int, int]],
    hit_top_level_at: Callable[[int, int], int],
    *,
    title_of: TitleOf,
    root_of: RootOf,
    owner_of: OwnerOf,
    already_hidden: frozenset[int] | set[int] = frozenset(),
) -> int | None:
    """代表点で最前面のトップレベル窓のうち、VTV 面でなくまだ隠していないものを1つ返す。"""
    for x, y in sample_points:
        if not rects_intersect(vtv_left, vtv_top, vtv_right, vtv_bottom, x, y, x + 1, y + 1):
            continue
        top = hit_top_level_at(x, y)
        if top == 0 or top in already_hidden:
            continue
        if belongs_to_vtv_surface(
            top, vtv_hwnd, title_of=title_of, root_of=root_of, owner_of=owner_of
        ):
            continue
        return top
    return None


def plan_hide_order(
    vtv_hwnd: int,
    vtv_left: int,
    vtv_top: int,
    vtv_right: int,
    vtv_bottom: int,
    hit_top_level_at: Callable[[int, int], int],
    *,
    title_of: TitleOf,
    root_of: RootOf,
    owner_of: OwnerOf,
    max_rounds: int = 48,
) -> list[int]:
    """最前面から1枚ずつ隠す順序を決める（実際の ShowWindow は呼ばない）。"""
    points = sample_points_in_rect(vtv_left, vtv_top, vtv_right, vtv_bottom)
    hidden: set[int] = set()
    order: list[int] = []
    for _ in range(max_rounds):
        next_hwnd = find_obscuring_top_level(
            vtv_hwnd,
            vtv_left,
            vtv_top,
            vtv_right,
            vtv_bottom,
            points,
            hit_top_level_at,
            title_of=title_of,
            root_of=root_of,
            owner_of=owner_of,
            already_hidden=hidden,
        )
        if next_hwnd is None:
            break
        hidden.add(next_hwnd)
        order.append(next_hwnd)
    return order


def overlapping_window_hwnds(
    vtv_hwnd: int,
    vtv_left: int,
    vtv_top: int,
    vtv_right: int,
    vtv_bottom: int,
    windows: Sequence[WindowInfo],
) -> list[int]:
    """交差するトップレベル窓の一覧（後方互換・テスト用）。"""
    overlaps: list[int] = []
    for hwnd, title, ole, oto, ori, obo in windows:
        if hwnd == vtv_hwnd or title in SKIP_TITLES:
            continue
        if rects_intersect(vtv_left, vtv_top, vtv_right, vtv_bottom, ole, oto, ori, obo):
            overlaps.append(hwnd)
    return overlaps