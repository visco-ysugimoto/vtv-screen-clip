"""切り抜き処理の共通ワークフロー。"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

from vtv_clip.crop import crop_camera_image
from vtv_clip.history import HistoryEntry, HistoryStore
from vtv_clip.paths import IMAGE_EXTENSIONS
from vtv_clip.platform_services import beep, capture_screen, copy_image_to_clipboard


class ClipResult:
    def __init__(
        self,
        image: Image.Image,
        entry: HistoryEntry | None = None,
    ) -> None:
        self.image = image
        self.entry = entry


def clip_from_image(
    image: Image.Image,
    store: HistoryStore | None,
    *,
    save_path: str | Path | None = None,
    to_clipboard: bool = True,
    source: str = "file",
    record_history: bool = True,
) -> ClipResult:
    cropped = crop_camera_image(image)
    if save_path:
        cropped.save(save_path)
    entry: HistoryEntry | None = None
    if record_history and store is not None:
        entry = store.add_cropped(cropped, source=source)
    if to_clipboard:
        copy_image_to_clipboard(cropped)
    return ClipResult(cropped, entry)


def clip_from_screen(
    store: HistoryStore | None,
    *,
    save_path: str | Path | None = None,
    to_clipboard: bool = True,
    record_history: bool = True,
) -> ClipResult:
    image = capture_screen()
    try:
        return clip_from_image(
            image,
            store,
            save_path=save_path,
            to_clipboard=to_clipboard,
            source="screen",
            record_history=record_history,
        )
    except LookupError as err:
        if sys.platform == "win32":
            from vtv_clip.platform_win import hint_if_obscured

            hint = hint_if_obscured()
            if hint:
                raise OSError(hint) from err
        raise


def run_screen_clip_with_feedback(
    store: HistoryStore | None,
    *,
    save_path: str | Path | None = None,
    to_clipboard: bool = True,
    record_history: bool = True,
    play_sound: bool = True,
) -> ClipResult:
    try:
        result = clip_from_screen(
            store,
            save_path=save_path,
            to_clipboard=to_clipboard,
            record_history=record_history,
        )
        if play_sound:
            beep(True)
        return result
    except (LookupError, OSError) as error:
        if play_sound:
            beep(False)
        raise error


def iter_folder_images(folder: Path) -> list[Path]:
    files = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
            files.append(path)
    return files