"""VTV 画像クリップのメイン GUI（PySide6）。"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QFont, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from vtv_clip.history import HistoryEntry, HistoryStore
from vtv_clip.paths import app_dir, load_hotkey
from vtv_clip.platform_services import (
    HotkeyRegistration,
    beep,
    copy_image_to_clipboard,
    set_dpi_aware,
)
from vtv_clip.thumbnails import make_thumbnail
from vtv_clip.workflow import clip_from_image, iter_folder_images, run_screen_clip_with_feedback


THUMB_SIZE = (160, 120)
PREVIEW_MAX = (720, 540)

STYLE = """
QMainWindow, QWidget#Root {
    background: #f4f6f8;
    color: #1c2430;
    font-family: "Yu Gothic UI", "Segoe UI";
    font-size: 13px;
}
QLabel#Title {
    font-size: 20px;
    font-weight: 700;
}
QLabel#Hint, QLabel#Meta, QLabel#Count {
    color: #5c6b7a;
}
QLabel#Hotkey {
    background: #e7eef8;
    color: #1d4f91;
    border-radius: 10px;
    padding: 6px 10px;
    font-weight: 600;
}
QFrame#Card {
    background: #ffffff;
    border: 1px solid #d9e1ea;
    border-radius: 12px;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    border-radius: 8px;
    padding: 8px 14px;
    min-height: 20px;
}
QPushButton:hover { background: #f3f7fb; }
QPushButton:disabled { color: #8b98a6; background: #eef2f5; }
QPushButton#Primary {
    background: #1f6feb;
    color: white;
    border: none;
    font-weight: 700;
    padding: 10px 16px;
}
QPushButton#Primary:hover { background: #1a5fd0; }
QPushButton#Primary:disabled { background: #9bb8e8; color: #f4f7fb; }
QPushButton#Danger {
    color: #9b2c2c;
    border-color: #e4bcbc;
}
QListWidget {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget::item {
    background: #ffffff;
    border: 1px solid #e2e8ef;
    border-radius: 10px;
    margin: 0 0 8px 0;
    padding: 6px;
}
QListWidget::item:selected {
    background: #eaf2ff;
    border: 1px solid #1f6feb;
    color: #1c2430;
}
QLabel#Banner {
    border-radius: 8px;
    padding: 8px 12px;
}
QLabel#Banner[kind="info"] { background: #eaf2ff; color: #1d4f91; }
QLabel#Banner[kind="ok"] { background: #e7f6ee; color: #1f7a46; }
QLabel#Banner[kind="error"] { background: #fdecec; color: #9b2c2c; }
QProgressBar {
    border: none;
    background: #e2e8ef;
    border-radius: 4px;
    height: 8px;
    text-align: center;
}
QProgressBar::chunk { background: #1f6feb; border-radius: 4px; }
"""


def _pil_to_pixmap(image: Image.Image) -> QPixmap:
    rgba = image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimage = QImage(data, rgba.width, rgba.height, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimage.copy())


class _Bridge(QObject):
    hotkey = Signal()
    clip_ready = Signal(object, object)
    clip_copied = Signal(str, object, object)
    clip_failed = Signal(str)
    clip_finished = Signal()
    batch_progress = Signal(int, int, int, int)
    batch_done = Signal(str, list)


class VtvClipApp(QMainWindow):
    def __init__(self, hotkey: str) -> None:
        super().__init__()
        set_dpi_aware()
        self.hotkey = hotkey
        self.store = HistoryStore()
        self._thumb_cache: dict[str, QPixmap] = {}
        self._entries: dict[str, HistoryEntry] = {}
        self._selected_id: str | None = None
        self._preview_pixmap: QPixmap | None = None
        self._screen_clip_busy = False
        self._batch_busy = False
        self._bridge = _Bridge()
        self._hotkey: HotkeyRegistration | None = None

        self.setWindowTitle("VTV画像クリップ")
        self.resize(1120, 720)
        self.setMinimumSize(980, 640)
        self._build_ui()
        self._bridge.hotkey.connect(self._on_screen_clip)
        self._bridge.clip_ready.connect(self._show_clip_in_history)
        self._bridge.clip_copied.connect(self._after_clip_success)
        self._bridge.clip_failed.connect(self._after_clip_fail)
        self._bridge.clip_finished.connect(self._clear_clip_busy)
        self._bridge.batch_progress.connect(self._update_batch_progress)
        self._bridge.batch_done.connect(self._after_batch)
        self.refresh_history()
        self._setup_hotkey()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("VTV画像クリップ")
        title.setObjectName("Title")
        hint = QLabel("グレーの枠に囲まれたカメラ画像だけを切り抜きます。")
        hint.setObjectName("Hint")
        title_box.addWidget(title)
        title_box.addWidget(hint)
        header.addLayout(title_box, 1)
        hotkey = QLabel(f"ショートカット  {self.hotkey}")
        hotkey.setObjectName("Hotkey")
        hotkey.setToolTip("hotkey.txt で変更できます")
        header.addWidget(hotkey, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        actions = QHBoxLayout()
        self.clip_button = QPushButton("画面から切り抜く")
        self.clip_button.setObjectName("Primary")
        self.clip_button.clicked.connect(self._on_screen_clip)
        self.open_button = QPushButton("画像ファイルを開く…")
        self.open_button.clicked.connect(self._on_open_file)
        self.batch_button = QPushButton("フォルダを一括処理…")
        self.batch_button.clicked.connect(self._on_folder_batch)
        for button in (self.clip_button, self.open_button, self.batch_button):
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.banner = QLabel("準備完了")
        self.banner.setObjectName("Banner")
        self.banner.setWordWrap(True)
        self.banner.setProperty("kind", "info")
        layout.addWidget(self.banner)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_history_card())
        splitter.addWidget(self._build_preview_card())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([640, 420])
        layout.addWidget(splitter, 1)

    def _build_history_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        head = QHBoxLayout()
        label = QLabel("切り抜き履歴")
        label.setFont(QFont("Yu Gothic UI", 12, QFont.Weight.Bold))
        self.count_label = QLabel("0 件")
        self.count_label.setObjectName("Count")
        head.addWidget(label)
        head.addStretch(1)
        head.addWidget(self.count_label)
        box.addLayout(head)
        note = QLabel("新しい順です。選ぶと右に表示します。ダブルクリックで再コピーします。")
        note.setObjectName("Hint")
        box.addWidget(note)

        self.history_list = QListWidget()
        self.history_list.setIconSize(QSize(*THUMB_SIZE))
        self.history_list.setSpacing(2)
        self.history_list.setUniformItemSizes(True)
        self.history_list.currentItemChanged.connect(self._on_history_selected)
        self.history_list.itemDoubleClicked.connect(self._on_history_activated)
        box.addWidget(self.history_list, 1)
        copy_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Return), self.history_list)
        copy_shortcut.activated.connect(self._on_copy_selected)
        enter_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Enter), self.history_list)
        enter_shortcut.activated.connect(self._on_copy_selected)

        tools = QHBoxLayout()
        refresh = QPushButton("履歴を更新")
        refresh.clicked.connect(self.refresh_history)
        self.clear_button = QPushButton("履歴をクリア…")
        self.clear_button.setObjectName("Danger")
        self.clear_button.clicked.connect(self._on_clear_history)
        tools.addWidget(refresh)
        tools.addStretch(1)
        tools.addWidget(self.clear_button)
        box.addLayout(tools)
        return card

    def _build_preview_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        label = QLabel("プレビュー")
        label.setFont(QFont("Yu Gothic UI", 12, QFont.Weight.Bold))
        box.addWidget(label)
        self.preview_label = QLabel("左の一覧から画像を選ぶと、ここに表示します。")
        self.preview_label.setObjectName("Hint")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setWordWrap(True)
        self.preview_label.setMinimumHeight(240)
        self.preview_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        box.addWidget(self.preview_label, 1)
        self.preview_meta = QLabel("")
        self.preview_meta.setObjectName("Meta")
        self.preview_meta.setWordWrap(True)
        box.addWidget(self.preview_meta)
        self.copy_button = QPushButton("選択をクリップボードへ")
        self.copy_button.setEnabled(False)
        self.copy_button.setToolTip("一覧で選んだ画像をコピーします。ダブルクリックまたは Enter でもコピーできます。")
        self.copy_button.clicked.connect(self._on_copy_selected)
        box.addWidget(self.copy_button)
        return card

    def _setup_hotkey(self) -> None:
        if sys.platform != "win32":
            self._set_banner("この環境ではホットキーは無効です。ボタンまたはファイル入力を使ってください。", "info")
            return

        def on_hotkey() -> None:
            self._bridge.hotkey.emit()

        self._hotkey = HotkeyRegistration(self.hotkey, on_hotkey)
        if not self._hotkey.register():
            self._set_banner(
                f"ショートカット {self.hotkey} を登録できません。"
                "他のソフトが使用中の可能性があります。hotkey.txt のキーを変えて再起動してください。",
                "error",
            )

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._hotkey:
            self._hotkey.unregister()
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_preview_pixmap()

    def _set_banner(self, text: str, kind: str = "info") -> None:
        self.banner.setText(text)
        self.banner.setProperty("kind", kind)
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)

    def _set_busy_controls(self, busy: bool) -> None:
        self.clip_button.setEnabled(not busy)
        self.open_button.setEnabled(not busy)
        self.batch_button.setEnabled(not busy)
        self.clear_button.setEnabled(not busy)

    def _on_screen_clip(self) -> None:
        if self._batch_busy:
            self._set_banner("一括処理中です。終わるまで画面の切り抜きはできません。", "info")
            return
        if self._screen_clip_busy:
            self._set_banner("切り抜き中です。終わるまで次の操作を待っています。", "info")
            return
        self._screen_clip_busy = True
        self._set_busy_controls(True)
        self._set_banner("画面を切り抜いています…", "info")

        def work() -> None:
            try:
                result = run_screen_clip_with_feedback(
                    self.store, to_clipboard=False, play_sound=False
                )
                entry = result.entry
                image = result.image
                self._bridge.clip_ready.emit(entry, image)
                copy_image_to_clipboard(image)
                beep(True)
                message = (
                    f"切り抜きました: {image.size[0]} x {image.size[1]} px（クリップボード）"
                )
                self._bridge.clip_copied.emit(message, entry, image)
            except LookupError as error:
                message = str(error)
                beep(False)
                self._bridge.clip_failed.emit(message)
            except OSError as error:
                message = str(error)
                beep(False)
                self._bridge.clip_failed.emit(message)
            finally:
                self._bridge.clip_finished.emit()

        threading.Thread(target=work, daemon=True).start()

    def _clear_clip_busy(self) -> None:
        self._screen_clip_busy = False
        if not self._batch_busy:
            self._set_busy_controls(False)

    def _show_clip_in_history(
        self,
        entry: HistoryEntry | None,
        source_image: Image.Image | None = None,
    ) -> None:
        if entry is None:
            return
        if entry.id in self._entries and self._find_row(entry.id) >= 0:
            return
        self._entries[entry.id] = entry
        self._insert_history_item(entry, 0, source_image)
        self.count_label.setText(f"{self.history_list.count()} 件")
        self.history_list.setCurrentRow(0)

    def _after_clip_success(
        self,
        message: str,
        entry: HistoryEntry | None = None,
        source_image: Image.Image | None = None,
    ) -> None:
        self._set_banner(message, "ok")
        if entry is not None:
            self._show_clip_in_history(entry, source_image)

    def _after_clip_fail(self, message: str) -> None:
        self._set_banner(message, "error")

    def _on_open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "切り抜く画像を選ぶ",
            str(app_dir()),
            "画像 (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp);;すべて (*.*)",
        )
        if not path:
            return
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "切り抜き結果の保存先（任意・キャンセル可）",
            str(app_dir()),
            "PNG (*.png)",
        )
        self._clip_file(Path(path), Path(save_path) if save_path else None)

    def _clip_file(self, path: Path, save_path: Path | None) -> None:
        try:
            with Image.open(path) as source:
                result = clip_from_image(
                    source,
                    self.store,
                    save_path=save_path,
                    to_clipboard=True,
                    source=f"file:{path.name}",
                )
            beep(True)
            message = f"切り抜きました: {result.image.size[0]} x {result.image.size[1]} px"
            if save_path:
                message += f" → {save_path}"
            else:
                message += "（クリップボード）"
            self._after_clip_success(message, result.entry, result.image)
        except (LookupError, OSError) as error:
            beep(False)
            self._after_clip_fail(str(error))

    def _on_folder_batch(self) -> None:
        if self._screen_clip_busy or self._batch_busy:
            self._set_banner("別の処理が終わるまで、一括処理は始められません。", "info")
            return
        folder = QFileDialog.getExistingDirectory(self, "画像フォルダを選ぶ", str(app_dir()))
        if not folder:
            return
        paths = iter_folder_images(Path(folder))
        if not paths:
            self._set_banner("このフォルダに対象の画像がありません。", "info")
            return
        self._batch_busy = True
        self._set_busy_controls(True)
        self.progress.setMaximum(len(paths))
        self.progress.setValue(0)
        self.progress.show()
        self._set_banner(f"一括処理中… 0 / {len(paths)}", "info")

        def work() -> None:
            ok = 0
            failures: list[str] = []
            last_cropped: Image.Image | None = None
            for index, path in enumerate(paths, start=1):
                try:
                    with Image.open(path) as source:
                        result = clip_from_image(
                            source,
                            self.store,
                            to_clipboard=False,
                            source=f"folder:{path.name}",
                        )
                    last_cropped = result.image
                    ok += 1
                except Exception as error:
                    failures.append(f"{path.name}: {error}")
                self._bridge.batch_progress.emit(index, len(paths), ok, len(failures))
            if last_cropped is not None:
                try:
                    copy_image_to_clipboard(last_cropped)
                except OSError:
                    pass
            summary = f"完了: 成功 {ok} 件"
            if failures:
                summary += f"、失敗 {len(failures)} 件"
            self._bridge.batch_done.emit(summary, failures)

        threading.Thread(target=work, daemon=True).start()

    def _update_batch_progress(self, current: int, total: int, ok: int, fail: int) -> None:
        self.progress.setValue(current)
        self._set_banner(f"一括処理中… {current} / {total}（成功 {ok}、失敗 {fail}）", "info")

    def _after_batch(self, summary: str, failures: list) -> None:
        self._batch_busy = False
        self.progress.hide()
        self._set_busy_controls(False)
        self.refresh_history()
        if failures:
            detail = " / ".join(failures[:3])
            if len(failures) > 3:
                detail += f" / …他 {len(failures) - 3} 件"
            self._set_banner(f"{summary}。{detail}", "error")
        else:
            self._set_banner(summary, "ok")

    def refresh_history(self) -> None:
        selected = self._selected_id
        self.history_list.clear()
        self._entries = {entry.id: entry for entry in self.store.list_entries()}
        live_ids = set(self._entries)
        self._thumb_cache = {key: value for key, value in self._thumb_cache.items() if key in live_ids}
        entries = list(self._entries.values())
        entries.sort(key=lambda entry: entry.created_at, reverse=True)
        self.count_label.setText(f"{len(entries)} 件")
        if not entries:
            self._selected_id = None
            self._show_empty_preview()
            self.copy_button.setEnabled(False)
            return
        for entry in entries:
            self._insert_history_item(entry, self.history_list.count())
        if selected and selected in self._entries:
            row = self._find_row(selected)
            if row >= 0:
                self.history_list.setCurrentRow(row)
                return
        self.history_list.setCurrentRow(0)

    def _show_empty_preview(self) -> None:
        self._preview_pixmap = None
        self.preview_label.setPixmap(QPixmap())
        self.preview_label.setText("左の一覧から画像を選ぶと、ここに表示します。")
        self.preview_meta.setText("")

    def _on_clear_history(self) -> None:
        if self._screen_clip_busy or self._batch_busy:
            self._set_banner("処理中は履歴を消せません。", "info")
            return
        entries = self.store.list_entries()
        saved_images = list(self.store.root.glob("*.png"))
        if not entries and not saved_images:
            self._set_banner("削除する履歴はありません。", "info")
            return
        box = QMessageBox(self)
        box.setWindowTitle("履歴をクリア")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("保存した履歴をすべて削除します。")
        box.setInformativeText(
            "一覧と clip_history 内の画像は消え、元に戻せません。\n削除してよろしいですか？"
        )
        delete_button = box.addButton("削除する", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.setEscapeButton(cancel_button)
        box.exec()
        if box.clickedButton() is not delete_button:
            self._set_banner("履歴の削除をやめました。", "info")
            return
        try:
            self.store.clear()
        except OSError as error:
            self._set_banner(str(error), "error")
            return
        self._selected_id = None
        self._thumb_cache.clear()
        self.refresh_history()
        self._set_banner("履歴をすべて削除しました。", "ok")

    def _thumb_pixmap(
        self,
        entry: HistoryEntry,
        source_image: Image.Image | None = None,
    ) -> QPixmap | None:
        cached = self._thumb_cache.get(entry.id)
        if cached is not None:
            return cached
        try:
            if source_image is not None:
                thumb = make_thumbnail(source_image, THUMB_SIZE)
            else:
                with Image.open(self.store.entry_path(entry)) as image:
                    thumb = make_thumbnail(image, THUMB_SIZE)
            pixmap = _pil_to_pixmap(thumb)
        except OSError:
            return None
        self._thumb_cache[entry.id] = pixmap
        return pixmap

    def _insert_history_item(
        self,
        entry: HistoryEntry,
        row: int,
        source_image: Image.Image | None = None,
    ) -> None:
        created = entry.created_at.replace("T", " ").split("+")[0][:19]
        item = QListWidgetItem(f"{created}\n{entry.width}×{entry.height} px\n{entry.source}")
        item.setData(Qt.ItemDataRole.UserRole, entry.id)
        pixmap = self._thumb_pixmap(entry, source_image)
        if pixmap is not None:
            item.setIcon(pixmap)
        item.setSizeHint(QSize(320, 136))
        self.history_list.insertItem(row, item)

    def _on_history_activated(self, item: QListWidgetItem) -> None:
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        entry = self._entries.get(entry_id)
        if entry is not None:
            self._copy_entry(entry)

    def _find_row(self, entry_id: str) -> int:
        for row in range(self.history_list.count()):
            item = self.history_list.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == entry_id:
                return row
        return -1

    def _on_history_selected(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None:
            return
        entry_id = current.data(Qt.ItemDataRole.UserRole)
        entry = self._entries.get(entry_id)
        if entry is not None:
            self._select_entry(entry)

    def _select_entry(
        self,
        entry: HistoryEntry,
        source_image: Image.Image | None = None,
    ) -> None:
        self._selected_id = entry.id
        try:
            if source_image is not None:
                preview = make_thumbnail(source_image, PREVIEW_MAX)
            else:
                with Image.open(self.store.entry_path(entry)) as image:
                    preview = make_thumbnail(image, PREVIEW_MAX)
            pixmap = _pil_to_pixmap(preview)
        except OSError as error:
            self._preview_pixmap = None
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(str(error))
            self.copy_button.setEnabled(False)
            return
        self._preview_pixmap = pixmap
        self.preview_label.setText("")
        self._apply_preview_pixmap()
        self.copy_button.setEnabled(True)
        created = entry.created_at.replace("T", " ").split("+")[0][:19]
        self.preview_meta.setText(f"{entry.width}×{entry.height} px\n{created}\n{entry.source}")

    def _apply_preview_pixmap(self) -> None:
        if self._preview_pixmap is None or self._preview_pixmap.isNull():
            return
        target = self.preview_label.size()
        if target.width() < 8 or target.height() < 8:
            return
        scaled = self._preview_pixmap.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)

    def _copy_entry(self, entry: HistoryEntry) -> None:
        try:
            image = self.store.load_image(entry)
            copy_image_to_clipboard(image)
            self._set_banner(
                f"クリップボードへコピーしました: {entry.width}×{entry.height} px",
                "ok",
            )
        except OSError as error:
            self._set_banner(str(error), "error")

    def _on_copy_selected(self) -> None:
        if not self._selected_id or self._selected_id not in self._entries:
            self._set_banner("履歴から画像を選択してください。", "info")
            return
        self._copy_entry(self._entries[self._selected_id])


def run_gui(hotkey: str | None = None) -> int:
    key = hotkey or load_hotkey("ctrl+alt+shift+c")
    set_dpi_aware()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    window = VtvClipApp(key)
    window.show()
    return app.exec()
