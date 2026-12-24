"""切り抜き履歴の永続化。"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from vtv_clip.crop import crop_camera_image
from vtv_clip.paths import history_dir


@dataclass(frozen=True)
class HistoryEntry:
    id: str
    filename: str
    created_at: str
    width: int
    height: int
    source: str

    def path_in(self, root: Path) -> Path:
        return root / self.filename


class HistoryStore:
    """clip_history/ に PNG と index.json を保存する。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or history_dir()
        self.index_path = self.root / "index.json"
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.index_path.is_file():
            self._write_index([])

    def list_entries(self) -> list[HistoryEntry]:
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        entries = [HistoryEntry(**item) for item in data]
        entries.sort(key=lambda e: e.created_at, reverse=True)
        return entries

    def add_cropped(
        self,
        image: Image.Image,
        *,
        source: str = "screen",
    ) -> HistoryEntry:
        entry_id = uuid.uuid4().hex
        filename = f"{entry_id}.png"
        path = self.root / filename
        image.convert("RGB").save(path, "PNG", compress_level=1)
        entry = HistoryEntry(
            id=entry_id,
            filename=filename,
            created_at=datetime.now(timezone.utc).isoformat(),
            width=image.size[0],
            height=image.size[1],
            source=source,
        )
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        data.append(
            {
                "id": entry.id,
                "filename": entry.filename,
                "created_at": entry.created_at,
                "width": entry.width,
                "height": entry.height,
                "source": entry.source,
            }
        )
        self._write_index(data)
        return entry

    def load_image(self, entry: HistoryEntry) -> Image.Image:
        with Image.open(entry.path_in(self.root)) as img:
            return img.convert("RGB")

    def entry_path(self, entry: HistoryEntry) -> Path:
        return entry.path_in(self.root)

    def clear(self) -> None:
        """保存画像と index を空にする。フォルダ自体は残す。"""
        for path in self.root.glob("*.png"):
            path.unlink()
        self._write_index([])

    def delete_entry(self, entry_id: str) -> None:
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        kept = []
        removed: dict | None = None
        for item in data:
            if item["id"] == entry_id:
                removed = item
            else:
                kept.append(item)
        if removed:
            path = self.root / removed["filename"]
            if path.is_file():
                path.unlink()
        self._write_index(kept)

    def _write_index(self, data: list[dict]) -> None:
        self.index_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def crop_and_record(
    store: HistoryStore,
    image: Image.Image,
    *,
    source: str,
    save_path: str | Path | None = None,
) -> Image.Image:
    cropped = crop_camera_image(image)
    if save_path:
        cropped.save(save_path)
    store.add_cropped(cropped, source=source)
    return cropped