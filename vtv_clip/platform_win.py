"""Windows 向けの画面キャプチャ、クリップボード、ホットキー。"""

from __future__ import annotations

import ctypes
import io
import time
from ctypes import wintypes

from PIL import Image, ImageGrab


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
            if user32.ShowWindow(other_hwnd, 0):
                hidden.append(other_hwnd)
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
    """Tk ウィンドウの HWND にホットキーを登録し、メインスレッドでポーリングする。"""

    WM_HOTKEY = 0x0312
    HOTKEY_ID = 1

    def __init__(self, hwnd: int, hotkey: str, on_trigger) -> None:
        self._hwnd = hwnd
        self._on_trigger = on_trigger
        self._modifiers, self._key = parse_hotkey(hotkey)
        self._registered = False
        self._user32 = ctypes.windll.user32
        self._user32.RegisterHotKey.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        ]
        self._user32.RegisterHotKey.restype = wintypes.BOOL
        self._msg = wintypes.MSG()

    def register(self) -> bool:
        ok = self._user32.RegisterHotKey(
            self._hwnd, self.HOTKEY_ID, self._modifiers, self._key
        )
        self._registered = bool(ok)
        return self._registered

    def unregister(self) -> None:
        if self._registered:
            self._user32.UnregisterHotKey(self._hwnd, self.HOTKEY_ID)
            self._registered = False

    def poll(self, tk_root) -> None:
        """Tk の after から呼ぶ。"""
        PM_REMOVE = 0x0001
        while self._user32.PeekMessageW(
            ctypes.byref(self._msg), None, 0, 0, PM_REMOVE
        ):
            if self._msg.message == self.WM_HOTKEY and self._msg.wParam == self.HOTKEY_ID:
                self._on_trigger()
            else:
                self._user32.TranslateMessage(ctypes.byref(self._msg))
                self._user32.DispatchMessageW(ctypes.byref(self._msg))
        tk_root.after(50, lambda: self.poll(tk_root))