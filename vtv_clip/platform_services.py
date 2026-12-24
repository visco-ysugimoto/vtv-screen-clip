"""画面キャプチャ・クリップボード・音・ホットキー（OS 別）。"""

from __future__ import annotations

import sys


def _is_windows() -> bool:
    return sys.platform == "win32"


if _is_windows():
    from vtv_clip.platform_win import (  # noqa: F401
        HotkeyRegistration,
        beep,
        capture_screen,
        copy_image_to_clipboard,
        parse_hotkey,
        set_dpi_aware,
    )
else:
    from vtv_clip.platform_stub import (  # noqa: F401
        HotkeyRegistration,
        beep,
        capture_screen,
        copy_image_to_clipboard,
        parse_hotkey,
        set_dpi_aware,
    )