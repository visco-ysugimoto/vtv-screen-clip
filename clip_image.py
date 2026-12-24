"""VTV-9000 の画面から、グレー余白に囲まれたカメラ画像だけを切り抜く。

使い方:
  python clip_image.py
      GUI を開く（既定）。ホットキーで画面切り抜きも可能。
  python clip_image.py --console
      従来どおりコンソール常駐（ショートカットのみ）。
  python clip_image.py --once
      今見えている画面を 1 回だけ切り抜く。
  python clip_image.py 画像.png --save 出力.png
      保存済みの画面コピーを切り抜く。
"""

from __future__ import annotations

import argparse
import sys
import time

from PIL import Image

from vtv_clip.history import HistoryStore
from vtv_clip.paths import load_hotkey
from vtv_clip.platform_services import beep, parse_hotkey, set_dpi_aware
from vtv_clip.workflow import clip_from_image, run_screen_clip_with_feedback


def _set_console_title(title: str) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except Exception:
        pass


def run_once(save_path: str | None, *, record_history: bool) -> int:
    store = HistoryStore() if record_history else None
    try:
        result = run_screen_clip_with_feedback(
            store,
            save_path=save_path,
            record_history=record_history,
        )
    except LookupError as error:
        print(error)
        return 1
    except OSError as error:
        print(error)
        return 1
    print(f"切り抜きました: {result.image.size[0]} x {result.image.size[1]} px（クリップボード）")
    return 0


def run_hotkey_console(hotkey: str) -> int:
    """従来のコンソール常駐モード（Windows のみ）。"""
    if sys.platform != "win32":
        print("コンソール常駐は Windows でのみ使えます。GUI を使ってください。")
        return 1

    import ctypes
    from ctypes import wintypes

    store = HistoryStore()
    modifiers, key = parse_hotkey(hotkey)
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
    print("終了するには、このウィンドウを閉じてください。")
    message = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) != 0:
            if message.message == 0x0312:
                try:
                    result = run_screen_clip_with_feedback(store)
                    stamp = time.strftime("%H:%M:%S")
                    print(
                        f"[{stamp}] {result.image.size[0]} x {result.image.size[1]} px をクリップボードへ入れました。"
                    )
                except LookupError as error:
                    print(f"[{time.strftime('%H:%M:%S')}] {error}")
                except OSError as error:
                    print(f"[{time.strftime('%H:%M:%S')}] {error}")
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
    finally:
        user32.UnregisterHotKey(None, hotkey_id)
    return 0


def main(argv: list[str]) -> int:
    set_dpi_aware()
    _set_console_title("VTV画像クリップ")
    parser = argparse.ArgumentParser(description="グレー枠内のカメラ画像を切り抜く")
    parser.add_argument("image", nargs="?", help="切り抜く画像ファイル。省略時は GUI または画面")
    parser.add_argument("--save", help="切り抜いた画像の保存先")
    parser.add_argument("--once", action="store_true", help="画面を 1 回だけ切り抜く")
    parser.add_argument(
        "--console",
        action="store_true",
        help="GUI の代わりにコンソール常駐（ショートカットのみ）",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="GUI を開く（ファイル引数が無いときの既定）",
    )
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
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="履歴フォルダへ保存しない",
    )
    args = parser.parse_args(argv)
    if "--hotkey" not in argv:
        args.hotkey = load_hotkey(args.hotkey)

    record_history = not args.no_history
    store = HistoryStore() if record_history else None

    if args.image:
        with Image.open(args.image) as source:
            try:
                result = clip_from_image(
                    source,
                    store,
                    save_path=args.save,
                    to_clipboard=not args.no_clipboard,
                    source=f"file:{args.image}",
                    record_history=record_history,
                )
            except LookupError as error:
                print(error)
                beep(False)
                return 1
        print(f"切り抜きました: {result.image.size[0]} x {result.image.size[1]} px")
        beep(True)
        return 0

    if args.once:
        return run_once(args.save, record_history=record_history)

    if args.console:
        return run_hotkey_console(args.hotkey)

    from vtv_clip.gui import run_gui

    return run_gui(args.hotkey)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))