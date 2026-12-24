"""Windows 向けの画面キャプチャ、クリップボード、ホットキー。"""

from __future__ import annotations

import ctypes
import io
import threading
import time
from ctypes import wintypes

from PIL import Image, ImageGrab

from vtv_clip.capture_errors import format_capture_blocked_message, window_display_name
from vtv_clip.capture_quality import image_mostly_blank
from vtv_clip.window_overlap import (
    find_obscuring_top_level,
    sample_points_in_rect,
)

PW_RENDERFULLCONTENT = 0x00000002
DIB_RGB_COLORS = 0
BI_RGB = 0


def set_dpi_aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _clipboard_api():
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
        if not user32.SetClipboardData(8, handle):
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


def _find_vtv_main_window() -> tuple[int, str, int, int, int, int] | None:
    user32 = ctypes.windll.user32
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    found: list[tuple[int, str, int, int, int, int]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _window_title(hwnd)
        if not title.startswith("VTV-9000"):
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        found.append((hwnd, title, rect.left, rect.top, rect.right, rect.bottom))
        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else None


GA_ROOT = 2
GW_OWNER = 4


def _root_hwnd(user32, hwnd: int) -> int:
    if not hwnd:
        return 0
    root = user32.GetAncestor(hwnd, GA_ROOT)
    return root or hwnd


def _owner_hwnd(user32, hwnd: int) -> int:
    return user32.GetWindow(hwnd, GW_OWNER) or 0


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def _bitmap_to_image(gdi32, hdc, bitmap, width: int, height: int) -> Image.Image:
    bmi = _BITMAPINFO()
    ctypes.memset(ctypes.byref(bmi), 0, ctypes.sizeof(bmi))
    bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = width
    bmi.bmiHeader.biHeight = -height
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = BI_RGB
    buffer = ctypes.create_string_buffer(width * height * 4)
    lines = gdi32.GetDIBits(hdc, bitmap, 0, height, buffer, ctypes.byref(bmi), DIB_RGB_COLORS)
    if lines == 0:
        raise OSError("GetDIBits failed")
    return Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)


ERROR_ACCESS_DENIED = 5


def _capture_hwnd_printwindow(hwnd: int) -> tuple[Image.Image | None, int | None]:
    """重なり窓に影響されず VTV  HWND の描画を取得する（PrintWindow）。"""
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL

    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None, None
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None, None

    hwnd_dc = user32.GetWindowDC(hwnd)
    if not hwnd_dc:
        return None, None
    try:
        mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
        if not mem_dc:
            return None, None
        try:
            bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, width, height)
            if not bmp:
                return None, None
            old = gdi32.SelectObject(mem_dc, bmp)
            last_error: int | None = None
            try:
                ok = user32.PrintWindow(hwnd, mem_dc, PW_RENDERFULLCONTENT)
                if not ok:
                    last_error = kernel32.GetLastError()
                    ok = user32.PrintWindow(hwnd, mem_dc, 0)
                if not ok:
                    if last_error is None:
                        last_error = kernel32.GetLastError()
                    return None, last_error
                return _bitmap_to_image(gdi32, mem_dc, bmp, width, height), None
            finally:
                gdi32.SelectObject(mem_dc, old)
                gdi32.DeleteObject(bmp)
        finally:
            gdi32.DeleteDC(mem_dc)
    finally:
        user32.ReleaseDC(hwnd, hwnd_dc)


def _capture_vtv_by_screen_grab(
    hwnd: int,
    left: int,
    top: int,
    right: int,
    bottom: int,
) -> tuple[Image.Image, set[int]]:
    """隠せる重なり窓だけ一時非表示にしてから bbox 撮影（フォールバック）。"""
    user32 = ctypes.windll.user32
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND

    points = sample_points_in_rect(left, top, right, bottom)

    def title_of(h: int) -> str:
        return _window_title(h)

    def root_of(h: int) -> int:
        return _root_hwnd(user32, h)

    def owner_of(h: int) -> int:
        return _owner_hwnd(user32, h)

    def hit_top(x: int, y: int) -> int:
        return _hit_top_level_at(user32, x, y)

    hidden: list[int] = []
    hidden_set: set[int] = set()
    blocked: set[int] = set()
    try:
        for _ in range(48):
            other = find_obscuring_top_level(
                hwnd,
                left,
                top,
                right,
                bottom,
                points,
                hit_top,
                title_of=title_of,
                root_of=root_of,
                owner_of=owner_of,
                already_hidden=hidden_set | blocked,
            )
            if other is None:
                break
            if user32.ShowWindow(other, 0):
                hidden.append(other)
                hidden_set.add(other)
            else:
                # 高整合性などで SW_HIDE できない窓（ACCESS_DENIED）はスキップ
                blocked.add(other)
        if hidden:
            time.sleep(0.15)
        return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True), blocked
    finally:
        for other_hwnd in hidden:
            user32.ShowWindow(other_hwnd, 8)


def _hit_top_level_at(user32, x: int, y: int) -> int:
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    point = wintypes.POINT(x, y)
    hwnd = user32.WindowFromPoint(point)
    return _root_hwnd(user32, hwnd)


def _obscuring_titles_over_vtv(
    hwnd: int,
    left: int,
    top: int,
    right: int,
    bottom: int,
) -> list[str]:
    user32 = ctypes.windll.user32
    points = sample_points_in_rect(left, top, right, bottom)

    def title_of(h: int) -> str:
        return _window_title(h)

    def root_of(h: int) -> int:
        return _root_hwnd(user32, h)

    def owner_of(h: int) -> int:
        return _owner_hwnd(user32, h)

    def hit_top(x: int, y: int) -> int:
        return _hit_top_level_at(user32, x, y)

    other = find_obscuring_top_level(
        hwnd,
        left,
        top,
        right,
        bottom,
        points,
        hit_top,
        title_of=title_of,
        root_of=root_of,
        owner_of=owner_of,
        already_hidden=frozenset(),
    )
    if other is None:
        return []
    return [window_display_name(title_of(other), other)]


def _still_covered_by_blocked(
    hwnd: int,
    left: int,
    top: int,
    right: int,
    bottom: int,
    blocked: set[int],
) -> bool:
    if not blocked:
        return False
    user32 = ctypes.windll.user32
    points = sample_points_in_rect(left, top, right, bottom)
    for x, y in points:
        top_hwnd = _hit_top_level_at(user32, x, y)
        if top_hwnd in blocked:
            return True
    return find_obscuring_top_level(
        hwnd,
        left,
        top,
        right,
        bottom,
        points,
        lambda px, py: _hit_top_level_at(user32, px, py),
        title_of=lambda h: _window_title(h),
        root_of=lambda h: _root_hwnd(user32, h),
        owner_of=lambda h: _owner_hwnd(user32, h),
        already_hidden=frozenset(),
    ) in blocked


def hint_if_obscured() -> str | None:
    """切り抜き失敗後、手前窓がまだあるときの案内文。"""
    vtv = _find_vtv_main_window()
    if vtv is None:
        return None
    hwnd, _title, left, top, right, bottom = vtv
    titles = _obscuring_titles_over_vtv(hwnd, left, top, right, bottom)
    if titles:
        return format_capture_blocked_message(titles)
    return None


def capture_screen() -> Image.Image:
    vtv = _find_vtv_main_window()
    if vtv is None:
        return ImageGrab.grab(all_screens=True)

    hwnd, _title, left, top, right, bottom = vtv
    printed, print_error = _capture_hwnd_printwindow(hwnd)
    if printed is not None and not image_mostly_blank(printed):
        return printed

    front_titles = _obscuring_titles_over_vtv(hwnd, left, top, right, bottom)
    if print_error == ERROR_ACCESS_DENIED and front_titles:
        raise OSError(format_capture_blocked_message(front_titles))

    image, blocked_hwnds = _capture_vtv_by_screen_grab(hwnd, left, top, right, bottom)
    if blocked_hwnds:
        blocked_titles = [
            window_display_name(_window_title(h), h) for h in sorted(blocked_hwnds)
        ]
        if _still_covered_by_blocked(hwnd, left, top, right, bottom, blocked_hwnds):
            raise OSError(format_capture_blocked_message(blocked_titles))

    if image_mostly_blank(image) and front_titles:
        raise OSError(format_capture_blocked_message(front_titles))

    return image


def beep(success: bool) -> None:
    import threading
    import winsound

    def play() -> None:
        if success:
            winsound.Beep(880, 70)
        else:
            winsound.Beep(220, 180)

    # 鳴らし終わりを待たず、履歴一覧の更新を先に進める。
    threading.Thread(target=play, daemon=False).start()


def parse_hotkey(text: str) -> tuple[int, int]:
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
        raise ValueError(f"ショートカットを解釈できません: {text}")
    if key is None or modifiers == 0:
        raise ValueError("ショートカットには修飾キーとキーの両方が必要です。例: ctrl+alt+shift+c")
    modifiers |= 0x4000
    return modifiers, key


class HotkeyRegistration:
    """別スレッドで RegisterHotKey(None) + GetMessage を回し、WM_HOTKEY を受ける。

    Tk の mainloop と同じ UI スレッドで PeekMessage すると WM_HOTKEY を取りこぼすため、
    従来のコンソール常駐と同様に専用スレッドでメッセージループを回す。
    """

    WM_HOTKEY = 0x0312
    WM_QUIT = 0x0012
    HOTKEY_ID = 1

    def __init__(self, hotkey: str, on_trigger) -> None:
        self._on_trigger = on_trigger
        self._modifiers, self._key = parse_hotkey(hotkey)
        self._user32 = ctypes.windll.user32
        self._kernel32 = ctypes.windll.kernel32
        self._user32.RegisterHotKey.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        ]
        self._user32.RegisterHotKey.restype = wintypes.BOOL
        self._user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
        ]
        self._user32.GetMessageW.restype = ctypes.c_int
        self._user32.PostThreadMessageW.argtypes = [
            wintypes.DWORD,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        self._user32.PostThreadMessageW.restype = wintypes.BOOL
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._registered = False
        self._ready = threading.Event()
        self._register_ok = False

    def register(self) -> bool:
        self._thread = threading.Thread(
            target=self._message_loop,
            name="vtv-hotkey",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=2.0)
        return self._register_ok

    def unregister(self) -> None:
        if self._thread_id is not None:
            self._user32.PostThreadMessageW(self._thread_id, self.WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._thread_id = None
        self._registered = False

    def _message_loop(self) -> None:
        self._thread_id = self._kernel32.GetCurrentThreadId()
        if not self._user32.RegisterHotKey(None, self.HOTKEY_ID, self._modifiers, self._key):
            self._register_ok = False
            self._ready.set()
            return
        self._register_ok = True
        self._registered = True
        self._ready.set()
        message = wintypes.MSG()
        try:
            while self._user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == self.WM_HOTKEY:
                    self._on_trigger()
                self._user32.TranslateMessage(ctypes.byref(message))
                self._user32.DispatchMessageW(ctypes.byref(message))
        finally:
            if self._registered:
                self._user32.UnregisterHotKey(None, self.HOTKEY_ID)
                self._registered = False