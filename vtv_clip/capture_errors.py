"""画面取得が手前の高権限窓などで妨げられたときの案内文。"""

from __future__ import annotations

CAPTURE_BLOCKED_GUIDANCE = (
    "手前のウィンドウを閉じるか、このアプリを管理者権限で起動してください。"
)


def format_capture_blocked_message(window_titles: list[str]) -> str:
    """ユーザー向けメッセージ（管理者起動は任意・起動.bat は変えない）。"""
    names = [name for name in window_titles if name]
    if names:
        joined = "」「".join(names)
        lead = f"VTV-9000 の手前に「{joined}」があるため、画面を取得できませんでした。"
    else:
        lead = (
            "VTV-9000 の手前に、権限の高いウィンドウがあるため、"
            "画面を取得できませんでした。"
        )
    return f"{lead}\n{CAPTURE_BLOCKED_GUIDANCE}"


def window_display_name(title: str, hwnd: int) -> str:
    text = title.strip()
    if text:
        return text
    return f"ウィンドウ (ID {hwnd})"