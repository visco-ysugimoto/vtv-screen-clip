"""VTV-9000 の画面から、グレー余白に囲まれたカメラ画像だけを切り抜く。

グレーの幅は画面ごとに変わる。上下の余白が無く、画像が縦いっぱいに
埋まっている場合でも、左右のグレー帯から範囲を決める。
画像が細長く、上下のグレーの方が広い場合も切り抜く。
左右のグレーが無く、画像が横いっぱいに広がっている場合も切り抜く。
検査枠の線がグレー側へはみ出していても、その線では範囲を広げない。

使い方:
  python clip_image.py
      常駐する。Ctrl+Alt+Shift+C で画面を切り抜き、クリップボードへ入れる。
  python clip_image.py --once
      今見えている画面を 1 回だけ切り抜く。
  python clip_image.py 画像.png --save 出力.png
      保存済みの画面コピーを切り抜く。

終了は、起動したコンソールを閉じる。
"""

from __future__ import annotations

import argparse
import ctypes
import io
import sys
import time
import winsound
from collections import Counter
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageGrab

# 平坦なグレーとみなす許容差。生の画面はほぼ一致する。
# 広げすぎると、画像の中の灰色まで枠と誤認する。
CANVAS_TOLERANCE = 4
MIN_MARGIN = 16
MIN_CONTENT_WIDTH = 80
# 細長い画像でも、この行数あれば横のグレー帯とみなす。
MIN_BAND_ROWS = 8
# グレー帯を横切る検査線。これより太い色の塊は画像の一部とみなす。
OVERLAY_SPAN = 12


def app_dir() -> Path:
    """実行ファイル、またはスクリプトがあるフォルダ。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def load_hotkey(default: str) -> str:
    """同じフォルダの hotkey.txt があれば、そのショートカットを使う。"""
    path = app_dir() / "hotkey.txt"
    if not path.is_file():
        return default
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            return text
    return default


def _set_console_title(title: str) -> None:
    try:
        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except Exception:
        pass


def _set_dpi_aware() -> None:
    """座標とキャプチャが拡大表示でずれないようにする。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _luminance(rgb: tuple[int, int, int]) -> float:
    return (rgb[0] + rgb[1] + rgb[2]) / 3.0


def _chroma(rgb: tuple[int, int, int]) -> int:
    return max(rgb) - min(rgb)


def detect_canvas_color(image: Image.Image) -> tuple[int, int, int]:
    """左寄りの、長く続く平坦なグレーの代表色を返す。"""
    rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    buckets: Counter[tuple[int, int, int]] = Counter()

    for y in range(0, height, 2):
        x = 0
        while x < width:
            color = pixels[x, y]
            if _chroma(color) > 8 or not (60 <= _luminance(color) <= 190):
                x += 1
                continue
            start = x
            base = color
            x += 1
            while x < width:
                sample = pixels[x, y]
                if _chroma(sample) > 8:
                    break
                if any(abs(sample[i] - base[i]) > 6 for i in range(3)):
                    break
                x += 1
            length = x - start
            if length >= 24 and start < width * 0.85:
                key = tuple((channel // 4) * 4 for channel in base)
                buckets[key] += length

    if not buckets:
        raise LookupError("グレーの表示領域が見つかりません。")
    color, _ = buckets.most_common(1)[0]
    return color


def _is_canvas(
    color: tuple[int, int, int],
    canvas: tuple[int, int, int],
    tolerance: int,
) -> bool:
    return _chroma(color) <= 10 and all(
        abs(color[i] - canvas[i]) <= tolerance for i in range(3)
    )


def _dominant_value(values: list[int], tolerance: int = 8) -> int:
    rounded = [(value // 4) * 4 for value in values]
    mode, _ = Counter(rounded).most_common(1)[0]
    cluster = [value for value in values if abs(value - mode) <= tolerance]
    cluster.sort()
    return cluster[len(cluster) // 2]


def _bridge_span(pixels, x: int, y: int, width: int, canvas, tolerance: int) -> int:
    """グレーを横切る細い色線の幅。線でなければ 0。

    線のあとでグレーが続かない（カメラ画像そのもの）場合は橋を架けない。
    """
    if x >= width or _is_canvas(pixels[x, y], canvas, tolerance):
        return 0
    end = x
    limit = min(width, x + OVERLAY_SPAN + 1)
    colorful = False
    while end < limit:
        sample = pixels[end, y]
        if _is_canvas(sample, canvas, tolerance):
            break
        if _chroma(sample) >= 16:
            colorful = True
        end += 1
    span = end - x
    if span == 0 or span > OVERLAY_SPAN or not colorful:
        return 0
    if end >= width or not _is_canvas(pixels[end, y], canvas, tolerance):
        return 0
    return span


def _near_canvas_span(pixels, x: int, y: int, width: int, canvas, tolerance: int) -> int:
    """許容差からわずかに外れた、ごく短いグレーの切れ目。"""
    if x >= width or _is_canvas(pixels[x, y], canvas, tolerance):
        return 0
    canvas_luminance = _luminance(canvas)
    end = x
    limit = min(width, x + 4)
    while end < limit:
        sample = pixels[end, y]
        if _is_canvas(sample, canvas, tolerance):
            break
        if _chroma(sample) >= 16:
            return 0
        if abs(_luminance(sample) - canvas_luminance) > 24:
            return 0
        end += 1
    span = end - x
    if span == 0 or span > 3:
        return 0
    if end >= width or not _is_canvas(pixels[end, y], canvas, tolerance):
        return 0
    return span


def _consume_canvas(pixels, x: int, y: int, width: int, canvas, tolerance: int) -> int:
    """x からグレーが続く位置まで進む。細い色線はグレーの一部として飛ばす。"""
    while x < width:
        if _is_canvas(pixels[x, y], canvas, tolerance):
            x += 1
            continue
        span = _bridge_span(pixels, x, y, width, canvas, tolerance)
        if not span:
            span = _near_canvas_span(pixels, x, y, width, canvas, tolerance)
        if span:
            x += span
            continue
        break
    return x


def _left_canvas_run(pixels, y: int, width: int, canvas, tolerance: int):
    """左端付近から続くグレー帯。(開始, 終了の次) を返す。"""
    x = 0
    while x < 80 and not _is_canvas(pixels[x, y], canvas, tolerance):
        x += 1
    if x >= 80 or not _is_canvas(pixels[x, y], canvas, tolerance):
        return None
    start = x
    x = _consume_canvas(pixels, x, y, width, canvas, tolerance)
    if x - start < MIN_MARGIN:
        return None
    return start, x


def _right_content_edge(pixels, y: int, width: int, content_left: int, canvas, tolerance: int):
    """画像の右にあるグレー帯の手前。帯が無ければ None。"""
    x = content_left
    while x < width:
        if _is_canvas(pixels[x, y], canvas, tolerance):
            start = x
            x = _consume_canvas(pixels, x, y, width, canvas, tolerance)
            if x - start >= MIN_MARGIN and start - content_left >= MIN_CONTENT_WIDTH:
                return start - 1
            continue
        x += 1
    return None


def _canvas_ratio(pixels, xs, ys, canvas, tolerance: int) -> float:
    """指定した画素のうち、グレー余白である割合。"""
    total = 0
    canvas_count = 0
    for y in ys:
        for x in xs:
            total += 1
            if _is_canvas(pixels[x, y], canvas, tolerance):
                canvas_count += 1
    if total == 0:
        return 1.0
    return canvas_count / total


def _take_length_cluster(rows: list[tuple]) -> tuple[list[tuple], list[tuple]]:
    """いちばん多い長さの行を取り出す。残りも返す。"""
    mode = _dominant_value([row[3] for row in rows], tolerance=16)
    tolerance = max(16, int(mode * 0.12))
    group = [row for row in rows if abs(row[3] - mode) <= tolerance]
    rest = [row for row in rows if abs(row[3] - mode) > tolerance]
    return group, rest


def _side_margin_rows(framed: list[tuple]) -> tuple[list[tuple], list[tuple]]:
    """画像の横にある短いグレー帯と、上下に広がる長い帯を分ける。

    画像が縦に長いときは短い帯の行数が多い。細長い画像では、上下の長い帯の方が多い。
    """
    clusters = []
    rest = framed
    while rest and len(clusters) < 4:
        group, rest = _take_length_cluster(rest)
        if len(group) < MIN_BAND_ROWS:
            break
        clusters.append(group)
    if not clusters:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    def length_of(group: list[tuple]) -> int:
        return _dominant_value([row[3] for row in group])

    longest = max(clusters, key=length_of)
    shorter = [group for group in clusters if group is not longest]
    side_rows = max(shorter, key=len) if shorter else longest
    bar_rows = longest if side_rows is not longest else []
    return side_rows, bar_rows


def _box_between_bars(pixels, width: int, canvas, framed: list[tuple]):
    """左にグレーが無い画像を、上下の長いグレー帯のあいだから決める。

    見つからなければ None。戻り値は (left, top, right, bottom)。
    """
    long_rows = [row for row in framed if row[3] >= MIN_CONTENT_WIDTH]
    if len(long_rows) < MIN_BAND_ROWS:
        return None
    far = _dominant_value([row[2] for row in long_rows])
    bars = [row for row in long_rows if abs(row[2] - far) <= 12 and row[3] >= width * 0.45]
    if len(bars) < MIN_BAND_ROWS:
        return None
    bars.sort(key=lambda row: row[0])
    spans = []
    start = prev = bars[0][0]
    for row in bars[1:]:
        if row[0] - prev > 3:
            spans.append((start, prev))
            start = row[0]
        prev = row[0]
    spans.append((start, prev))
    spans = [span for span in spans if span[1] - span[0] + 1 >= MIN_BAND_ROWS]
    if len(spans) < 2:
        return None

    gray_left = _dominant_value([row[1] for row in bars])
    gray_right = far - 1
    if gray_right - gray_left < MIN_CONTENT_WIDTH:
        return None

    best = None
    for upper, lower in zip(spans, spans[1:]):
        top = upper[1] + 1
        bottom = lower[0] - 1
        if bottom - top + 1 < MIN_BAND_ROWS:
            continue
        photo_rows = 0
        checked = 0
        for y in range(top, bottom + 1, 2):
            checked += 1
            ratio = _canvas_ratio(
                pixels,
                range(gray_left, gray_right + 1, 4),
                (y,),
                canvas,
                CANVAS_TOLERANCE,
            )
            if ratio < 0.65:
                photo_rows += 1
        if checked == 0 or photo_rows / checked < 0.45:
            continue
        if best is None or photo_rows > best[0]:
            best = (photo_rows, gray_left, top, gray_right, bottom)
    if best is None:
        return None

    _, left, top, right, bottom = best

    def column_luminance(x: int) -> float:
        total = 0.0
        count = 0
        for y in range(top, bottom + 1, 2):
            color = pixels[x, y]
            total += (color[0] + color[1] + color[2]) / 3.0
            count += 1
        return total / count if count else 0.0

    image_luminance = column_luminance(left)
    while left > 0 and gray_left - left < 24:
        ratio = _canvas_ratio(
            pixels,
            (left - 1,),
            range(top, bottom + 1, 2),
            canvas,
            CANVAS_TOLERANCE,
        )
        if ratio >= 0.5 or abs(column_luminance(left - 1) - image_luminance) > 40:
            break
        left -= 1

    edges = []
    for y in range(top, bottom + 1, 2):
        edge = _right_content_edge(
            pixels, y, min(width, right + 2), left, canvas, CANVAS_TOLERANCE
        )
        if edge is not None and edge < right - 2:
            edges.append(edge)
    if len(edges) >= max(MIN_BAND_ROWS, (bottom - top) // 4):
        right = _dominant_value(edges)
    return left, top, right, bottom


def find_camera_box(image: Image.Image) -> tuple[int, int, int, int]:
    """カメラ画像の (left, top, right, bottom)。right/bottom は含む。

    上下のグレーが無い（縦いっぱいに埋まっている）場合は、左右の帯で高さを決める。
    画像が細長く、上下のグレーの方が広い場合も、横の短い帯から範囲を決める。
    左右のグレーが無く、画像が横いっぱいに広がっている場合は、上下の帯のあいだを使う。
    右の帯が無い場合は、上下の帯の端を右端にする。
    グレーへはみ出した検査線は、境界を決めるときだけグレーと同じ扱いにする。
    """
    rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    canvas = detect_canvas_color(rgb)

    framed = []
    for y in range(height):
        run = _left_canvas_run(pixels, y, width, canvas, CANVAS_TOLERANCE)
        if run:
            framed.append((y, run[0], run[1], run[1] - run[0]))
    if len(framed) < MIN_BAND_ROWS:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    side_rows, bar_rows = _side_margin_rows(framed)
    if len(side_rows) < MIN_BAND_ROWS:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    content_left = _dominant_value([end for _, _, end, _ in side_rows])
    aligned = [row for row in side_rows if abs(row[2] - content_left) <= 10]
    if len(aligned) < MIN_BAND_ROWS:
        raise LookupError("グレーに囲まれた画像が見つかりません。")

    rights = []
    for y, _, _, _ in aligned:
        edge = _right_content_edge(pixels, y, width, content_left, canvas, CANVAS_TOLERANCE)
        if edge is not None:
            rights.append(edge)
    from_band = False
    if len(rights) >= len(aligned) * 0.5:
        content_right = _dominant_value(rights)
    elif bar_rows:
        content_right = _dominant_value([end for _, _, end, _ in bar_rows]) - 1
    else:
        band = _box_between_bars(pixels, width, canvas, framed)
        if band is None:
            raise LookupError("画像の右端を決められません。")
        content_left, top, content_right, bottom = band
        from_band = True

    if not from_band:
        top = min(y for y, _, _, _ in aligned)
        bottom = max(y for y, _, _, _ in aligned)

    def margin_row(y: int) -> bool:
        # カラー画像も残す。グレーが大半の行だけを外す。
        return _canvas_ratio(
            pixels,
            range(content_left, content_right + 1),
            (y,),
            canvas,
            CANVAS_TOLERANCE,
        ) > 0.8

    def margin_column(x: int) -> bool:
        return _canvas_ratio(
            pixels,
            (x,),
            range(top, bottom + 1),
            canvas,
            CANVAS_TOLERANCE,
        ) > 0.8

    while top < bottom and margin_row(top):
        top += 1
    while bottom > top and margin_row(bottom):
        bottom -= 1
    while content_left < content_right and margin_column(content_left):
        content_left += 1
    while content_right > content_left and margin_column(content_right):
        content_right -= 1

    if bottom - top < MIN_BAND_ROWS or content_right - content_left < MIN_CONTENT_WIDTH:
        raise LookupError("切り抜ける画像が小さすぎます。")
    return content_left, top, content_right, bottom


def crop_camera_image(image: Image.Image) -> Image.Image:
    left, top, right, bottom = find_camera_box(image)
    return image.crop((left, top, right + 1, bottom + 1))


def _clipboard_api():
    """64bit でもハンドルが切れないように型を決める。"""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    return user32, kernel32


def copy_image_to_clipboard(image: Image.Image) -> None:
    """画像をクリップボードへ入れる。成功後のメモリは OS が所有する。"""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "BMP")
    dib = buffer.getvalue()[14:]

    user32, kernel32 = _clipboard_api()
    if not user32.OpenClipboard(None):
        raise OSError("クリップボードを開けません。")
    handle = None
    transferred = False
    try:
        if not user32.EmptyClipboard():
            raise OSError("クリップボードを空にできません。")
        GMEM_MOVEABLE = 0x0002
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(dib))
        if not handle:
            raise OSError("クリップボード用のメモリを確保できません。")
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise OSError("クリップボード用のメモリをロックできません。")
        ctypes.memmove(pointer, dib, len(dib))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(8, handle):  # CF_DIB
            raise OSError("クリップボードへ画像を設定できません。")
        transferred = True
    finally:
        user32.CloseClipboard()
        if handle and not transferred:
            kernel32.GlobalFree(handle)


def _window_title(hwnd) -> str:
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _visible_windows():
    user32 = ctypes.windll.user32
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _window_title(hwnd)
        if not title:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        found.append((hwnd, title, rect.left, rect.top, rect.right, rect.bottom))
        return True

    user32.EnumWindows(callback, 0)
    return found


def capture_screen() -> Image.Image:
    """VTV-9000 のウィンドウを撮る。重なった窓は撮影の間だけ隠す。"""
    windows = _visible_windows()
    vtv = next((item for item in windows if item[1].startswith("VTV-9000")), None)
    if vtv is None:
        return ImageGrab.grab(all_screens=True)

    hwnd, _title, left, top, right, bottom = vtv
    view_width = right - left
    view_height = bottom - top
    overlaps = []
    for other_hwnd, title, ole, oto, ori, obo in windows:
        if other_hwnd == hwnd or title in ("Program Manager",):
            continue
        if ori - ole > view_width * 0.9 and obo - oto > view_height * 0.9:
            continue
        if ole < right and ori > left and oto < bottom and obo > top:
            overlaps.append(other_hwnd)

    user32 = ctypes.windll.user32
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    hidden = []
    try:
        for other_hwnd in overlaps:
            if user32.ShowWindow(other_hwnd, 0):  # SW_HIDE
                hidden.append(other_hwnd)
        if hidden:
            time.sleep(0.15)
        return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    finally:
        for other_hwnd in hidden:
            user32.ShowWindow(other_hwnd, 8)  # SW_SHOWNA


def _beep(success: bool) -> None:
    if success:
        winsound.Beep(880, 70)
    else:
        winsound.Beep(220, 180)


def clip_from_image(image: Image.Image, save_path: str | None, to_clipboard: bool) -> Image.Image:
    cropped = crop_camera_image(image)
    if save_path:
        cropped.save(save_path)
    if to_clipboard:
        copy_image_to_clipboard(cropped)
    return cropped


def run_once(save_path: str | None) -> int:
    try:
        cropped = clip_from_image(capture_screen(), save_path, to_clipboard=True)
    except LookupError as error:
        print(error)
        _beep(False)
        return 1
    print(f"切り抜きました: {cropped.size[0]} x {cropped.size[1]} px（クリップボード）")
    _beep(True)
    return 0


def _parse_hotkey(text: str) -> tuple[int, int]:
    parts = [part.strip().lower() for part in text.split("+") if part.strip()]
    modifiers = 0
    key = None
    mod_map = {
        "ctrl": 0x0002,
        "control": 0x0002,
        "alt": 0x0001,
        "shift": 0x0004,
        "win": 0x0008,
    }
    for part in parts:
        if part in mod_map:
            modifiers |= mod_map[part]
            continue
        if len(part) == 1 and "a" <= part <= "z":
            key = ord(part.upper())
            continue
        if part.startswith("f") and part[1:].isdigit():
            number = int(part[1:])
            if 1 <= number <= 24:
                key = 0x70 + number - 1
                continue
        raise SystemExit(f"ショートカットを解釈できません: {text}")
    if key is None or modifiers == 0:
        raise SystemExit("ショートカットには修飾キーとキーの両方が必要です。例: ctrl+alt+shift+c")
    modifiers |= 0x4000  # MOD_NOREPEAT
    return modifiers, key


def run_hotkey(hotkey: str) -> int:
    modifiers, key = _parse_hotkey(hotkey)
    user32 = ctypes.windll.user32
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.GetMessageW.restype = ctypes.c_int
    hotkey_id = 1
    if not user32.RegisterHotKey(None, hotkey_id, modifiers, key):
        print(f"ショートカット {hotkey} を登録できません。他のソフトが使用中の可能性があります。")
        return 1

    print(f"待機中です。VTV-9000 を表示して {hotkey} を押すと、グレー枠の中の画像をコピーします。")
    print("画像の上に別の窓があるときは、撮影の一瞬だけその窓を隠します。")
    print("終了するには、このウィンドウを閉じてください。")
    message = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) != 0:
            if message.message == 0x0312:  # WM_HOTKEY
                try:
                    cropped = clip_from_image(capture_screen(), None, to_clipboard=True)
                    stamp = time.strftime("%H:%M:%S")
                    print(f"[{stamp}] {cropped.size[0]} x {cropped.size[1]} px をクリップボードへ入れました。")
                    _beep(True)
                except LookupError as error:
                    print(f"[{time.strftime('%H:%M:%S')}] {error}")
                    _beep(False)
                except OSError as error:
                    print(f"[{time.strftime('%H:%M:%S')}] {error}")
                    _beep(False)
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
    finally:
        user32.UnregisterHotKey(None, hotkey_id)
    return 0


def main(argv: list[str]) -> int:
    _set_dpi_aware()
    _set_console_title("VTV画像クリップ")
    parser = argparse.ArgumentParser(description="グレー枠内のカメラ画像を切り抜く")
    parser.add_argument("image", nargs="?", help="切り抜く画像ファイル。省略時は画面を使う")
    parser.add_argument("--save", help="切り抜いた画像の保存先")
    parser.add_argument("--once", action="store_true", help="画面を 1 回だけ切り抜く")
    parser.add_argument(
        "--hotkey",
        default="ctrl+alt+shift+c",
        help="常駐時のショートカット（既定: ctrl+alt+shift+c）",
    )
    parser.add_argument(
        "--no-clipboard",
        action="store_true",
        help="クリップボードへ入れない（--save と一緒に使う）",
    )
    args = parser.parse_args(argv)
    if "--hotkey" not in argv:
        args.hotkey = load_hotkey(args.hotkey)

    if args.image:
        with Image.open(args.image) as source:
            cropped = clip_from_image(
                source,
                args.save,
                to_clipboard=not args.no_clipboard,
            )
        print(f"切り抜きました: {cropped.size[0]} x {cropped.size[1]} px")
        return 0
    if args.once:
        return run_once(args.save)
    return run_hotkey(args.hotkey)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
