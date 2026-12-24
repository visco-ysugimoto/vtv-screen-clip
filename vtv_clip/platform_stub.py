"""Windows 以外でのテスト用スタブ。"""

from __future__ import annotations

from PIL import Image


def set_dpi_aware() -> None:
    pass


_last_clipboard: Image.Image | None = None


def copy_image_to_clipboard(image: Image.Image) -> None:
    global _last_clipboard
    _last_clipboard = image.convert("RGB")


def get_last_clipboard_image() -> Image.Image | None:
    return _last_clipboard


def capture_screen() -> Image.Image:
    raise OSError("この環境では画面キャプチャは使えません。")


def beep(success: bool) -> None:
    pass


def parse_hotkey(text: str) -> tuple[int, int]:
    return 0, 0


class HotkeyRegistration:
    def __init__(self, hwnd: int, hotkey: str, on_trigger) -> None:
        self._on_trigger = on_trigger

    def register(self) -> bool:
        return False

    def unregister(self) -> None:
        pass

    def poll(self, tk_root) -> None:
        tk_root.after(1000, lambda: self.poll(tk_root))