"""Windows 向けの画面キャプチャ、クリップボード、ホットキー。"""

from __future__ import annotations

import ctypes
import io
import threading
import time
from ctypes import wintypes

from PIL import Image, ImageGrab

from vtv_clip.window_overlap import (
    find_obscuring_top_level,
    sample_points_in_rect,
)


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


def _hit_top_level_at(user32, x: int, y: int) -> int:
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    point = wintypes.POINT(x, y)
    hwnd = user32.WindowFromPoint(point)
    return _root_hwnd(user32, hwnd)


def capture_screen() -> Image.Image:
    vtv = _find_vtv_main_window()
    if vtv is None:
        return ImageGrab.grab(all_screens=True)

    hwnd, _title, left, top, right, bottom = vtv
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
                already_hidden=hidden_set,
            )
            if other is None:
                break
            if user32.ShowWindow(other, 0):
                hidden.append(other)
                hidden_set.add(other)
        if hidden:
            time.sleep(0.15)
        return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    finally:
        for other_hwnd in hidden:
            user32.ShowWindow(other_hwnd, 8)


def beep(success: bool) -> None:
    import winsound

    if success:
        winsound.Beep(880, 70)
    else:
        winsound.Beep(220, 180)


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