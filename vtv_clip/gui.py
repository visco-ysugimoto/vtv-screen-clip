"""VTV 画像クリップのメイン GUI（tkinter）。"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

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
PREVIEW_MAX = (480, 360)


class VtvClipApp:
    def __init__(self, hotkey: str) -> None:
        set_dpi_aware()
        self.hotkey = hotkey
        self.store = HistoryStore()
        self._thumb_refs: list[ImageTk.PhotoImage] = []
        self._thumb_cache: dict[str, ImageTk.PhotoImage] = {}
        self._selected_id: str | None = None
        self._screen_clip_busy = False

        self.root = tk.Tk()
        self.root.title("VTV画像クリップ")
        self.root.minsize(720, 520)
        self._build_ui()
        self._hotkey: HotkeyRegistration | None = None
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh_history()
        self._setup_hotkey()

    def _build_ui(self) -> None:
        toolbar = ttk.Frame(self.root, padding=8)
        toolbar.pack(fill=tk.X)

        ttk.Button(toolbar, text="画面から切り抜く", command=self._on_screen_clip).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="画像ファイルを開く…", command=self._on_open_file).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="フォルダを一括処理…", command=self._on_folder_batch).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="選択をクリップボードへ", command=self._on_copy_selected).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="履歴を更新", command=self.refresh_history).pack(side=tk.LEFT)

        hotkey_label = ttk.Label(
            toolbar,
            text=f"ショートカット: {self.hotkey}  （hotkey.txt で変更）",
        )
        hotkey_label.pack(side=tk.RIGHT)

        self.status = tk.StringVar(value="準備完了")
        self.status_bar = ttk.Label(self.root, textvariable=self.status, anchor=tk.W, padding=(8, 4))
        self.status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        paned = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        history_frame = ttk.LabelFrame(paned, text="切り抜き履歴（新しい順）", padding=4)
        preview_frame = ttk.LabelFrame(paned, text="プレビュー", padding=8)
        paned.add(history_frame, weight=2)
        paned.add(preview_frame, weight=1)

        canvas_wrap = ttk.Frame(history_frame)
        canvas_wrap.pack(fill=tk.BOTH, expand=True)
        self.history_canvas = tk.Canvas(canvas_wrap, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_wrap, orient=tk.VERTICAL, command=self.history_canvas.yview)
        self.history_inner = ttk.Frame(self.history_canvas)
        self.history_inner.bind(
            "<Configure>",
            lambda _e: self.history_canvas.configure(scrollregion=self.history_canvas.bbox("all")),
        )
        self.history_canvas.create_window((0, 0), window=self.history_inner, anchor=tk.NW)
        self.history_canvas.configure(yscrollcommand=scrollbar.set)
        self.history_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.preview_label = ttk.Label(preview_frame, text="履歴の画像を選択してください")
        self.preview_label.pack(fill=tk.BOTH, expand=True)
        self.preview_meta = ttk.Label(preview_frame, text="")
        self.preview_meta.pack(fill=tk.X, pady=(8, 0))

        self.progress = ttk.Progressbar(self.root, mode="determinate")
        self.progress.pack(fill=tk.X, padx=8, pady=(0, 4))
        self.progress.pack_forget()

    def _setup_hotkey(self) -> None:
        if sys.platform != "win32":
            self.status.set("この環境ではホットキーは無効です。ボタンまたはファイル入力を使ってください。")
            return
        def on_hotkey() -> None:
            self.root.after(0, self._on_screen_clip)

        self._hotkey = HotkeyRegistration(self.hotkey, on_hotkey)
        if not self._hotkey.register():
            messagebox.showwarning(
                "ショートカット",
                f"ショートカット {self.hotkey} を登録できません。"
                "他のソフトが使用中の可能性があります。hotkey.txt のキーを変えて再起動してください。",
            )

    def _on_close(self) -> None:
        if self._hotkey:
            self._hotkey.unregister()
        self.root.destroy()

    def _set_status(self, text: str) -> None:
        self.status.set(text)

    def _on_screen_clip(self) -> None:
        if self._screen_clip_busy:
            return
        self._screen_clip_busy = True
        self._set_status("画面を切り抜いています…")
        self.root.update_idletasks()

        def work() -> None:
            try:
                result = run_screen_clip_with_feedback(
                    self.store, to_clipboard=False, play_sound=False
                )
                entry = result.entry
                image = result.image
                # 一覧はクリップボード書き込みより先に出す。
                self.root.after(
                    0,
                    lambda ent=entry, im=image: self._show_clip_in_history(ent, im),
                )
                copy_image_to_clipboard(image)
                beep(True)
                msg = f"切り抜きました: {image.size[0]} x {image.size[1]} px（クリップボード）"
                self.root.after(
                    0,
                    lambda m=msg, ent=entry, im=image: self._after_clip_success(m, ent, im),
                )
            except LookupError as error:
                message = str(error)
                beep(False)
                self.root.after(0, lambda message=message: self._after_clip_fail(message))
            except OSError as error:
                message = str(error)
                beep(False)
                self.root.after(0, lambda message=message: self._after_clip_fail(message))
            finally:
                self.root.after(0, lambda: setattr(self, "_screen_clip_busy", False))

        threading.Thread(target=work, daemon=True).start()

    def _show_clip_in_history(
        self,
        entry: HistoryEntry | None,
        source_image: Image.Image | None = None,
    ) -> None:
        if entry is None:
            return
        already_shown = any(
            getattr(child, "_history_id", None) == entry.id
            for child in self.history_inner.winfo_children()
        )
        if already_shown:
            return
        self._prepend_history_entry(entry, source_image)
        self.root.update_idletasks()

    def _after_clip_success(
        self,
        message: str,
        entry: HistoryEntry | None = None,
        source_image: Image.Image | None = None,
    ) -> None:
        self._set_status(message)
        if entry is not None:
            self._show_clip_in_history(entry, source_image)
        else:
            self.refresh_history()

    def _after_clip_fail(self, message: str) -> None:
        self._set_status(message)
        messagebox.showerror("切り抜き失敗", message)

    def _on_open_file(self) -> None:
        path = filedialog.askopenfilename(
            title="切り抜く画像を選ぶ",
            initialdir=str(app_dir()),
            filetypes=[
                ("画像", "*.png;*.jpg;*.jpeg;*.bmp;*.gif;*.tif;*.tiff;*.webp"),
                ("すべて", "*.*"),
            ],
        )
        if not path:
            return
        save_path = filedialog.asksaveasfilename(
            title="切り抜き結果の保存先（任意・キャンセル可）",
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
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
            from vtv_clip.platform_services import beep

            beep(True)
            msg = f"切り抜きました: {result.image.size[0]} x {result.image.size[1]} px"
            if save_path:
                msg += f" → {save_path}"
            else:
                msg += "（クリップボード）"
            self._after_clip_success(msg, result.entry, result.image)
        except (LookupError, OSError) as error:
            from vtv_clip.platform_services import beep

            beep(False)
            self._after_clip_fail(str(error))

    def _on_folder_batch(self) -> None:
        folder = filedialog.askdirectory(title="画像フォルダを選ぶ", initialdir=str(app_dir()))
        if not folder:
            return
        paths = iter_folder_images(Path(folder))
        if not paths:
            messagebox.showinfo("一括処理", "このフォルダに対象の画像がありません。")
            return
        if not self.progress.winfo_ismapped():
            self.progress.pack(fill=tk.X, padx=8, pady=(0, 4), before=self.status_bar)
        self.progress["maximum"] = len(paths)
        self.progress["value"] = 0
        self._set_status(f"一括処理中… 0 / {len(paths)}")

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
                self.root.after(
                    0,
                    lambda i=index, o=ok, f=len(failures): self._update_batch_progress(
                        i, len(paths), o, f
                    ),
                )
            if last_cropped is not None:
                try:
                    copy_image_to_clipboard(last_cropped)
                except OSError:
                    pass
            summary = f"完了: 成功 {ok} 件"
            if failures:
                summary += f"、失敗 {len(failures)} 件"
            self.root.after(
                0,
                lambda: self._after_batch(summary, failures),
            )

        threading.Thread(target=work, daemon=True).start()

    def _update_batch_progress(self, current: int, total: int, ok: int, fail: int) -> None:
        self.progress["value"] = current
        self._set_status(f"一括処理中… {current} / {total}（成功 {ok}、失敗 {fail}）")

    def _after_batch(self, summary: str, failures: list[str]) -> None:
        self.progress.pack_forget()
        self._set_status(summary)
        self.refresh_history()
        if failures:
            detail = "\n".join(failures[:12])
            if len(failures) > 12:
                detail += f"\n…他 {len(failures) - 12} 件"
            messagebox.showwarning("一括処理", f"{summary}\n\n{detail}")
        else:
            messagebox.showinfo("一括処理", summary)

    def refresh_history(self) -> None:
        for child in self.history_inner.winfo_children():
            child.destroy()
        self._thumb_refs.clear()
        live_ids = {e.id for e in self.store.list_entries()}
        self._thumb_cache = {k: v for k, v in self._thumb_cache.items() if k in live_ids}
        entries = self.store.list_entries()
        if not entries:
            ttk.Label(self.history_inner, text="まだ履歴がありません。").pack(anchor=tk.W, padx=4, pady=4)
            return
        for row, entry in enumerate(entries):
            self._add_history_row(entry, row)
        if self._selected_id:
            self._select_entry_by_id(self._selected_id)

    def _prepend_history_entry(
        self,
        entry: HistoryEntry,
        source_image: Image.Image | None = None,
    ) -> None:
        for child in list(self.history_inner.winfo_children()):
            info = child.grid_info()
            if not info:
                child.destroy()
                continue
            child.grid(row=int(info["row"]) + 1)
        self._add_history_row(entry, 0, source_image=source_image)
        self._select_entry(entry, source_image=source_image)

    def _thumb_photo(
        self,
        entry: HistoryEntry,
        *,
        source_image: Image.Image | None = None,
    ) -> ImageTk.PhotoImage | None:
        if entry.id in self._thumb_cache:
            return self._thumb_cache[entry.id]
        try:
            if source_image is not None:
                thumb_img = make_thumbnail(source_image, THUMB_SIZE)
            else:
                with Image.open(self.store.entry_path(entry)) as img:
                    thumb_img = make_thumbnail(img, THUMB_SIZE)
            photo = ImageTk.PhotoImage(thumb_img)
        except OSError:
            return None
        self._thumb_cache[entry.id] = photo
        self._thumb_refs.append(photo)
        return photo

    def _add_history_row(
        self,
        entry: HistoryEntry,
        row: int,
        *,
        source_image: Image.Image | None = None,
    ) -> None:
        frame = ttk.Frame(self.history_inner, padding=4)
        frame._history_id = entry.id
        frame.grid(row=row, column=0, sticky=tk.EW, pady=2)
        thumb = self._thumb_photo(entry, source_image=source_image)
        if thumb is None:
            ttk.Label(frame, text=entry.filename).pack(side=tk.LEFT)
            return
        btn = ttk.Button(
            frame,
            image=thumb,
            command=lambda e=entry: self._select_entry(e),
        )
        btn.pack(side=tk.LEFT)
        created = entry.created_at.replace("T", " ").split("+")[0][:19]
        meta = f"{created}  {entry.width}×{entry.height}  {entry.source}"
        ttk.Label(frame, text=meta, wraplength=360).pack(side=tk.LEFT, padx=8)
        ttk.Button(frame, text="コピー", command=lambda e=entry: self._copy_entry(e)).pack(
            side=tk.RIGHT
        )

    def _select_entry(
        self,
        entry: HistoryEntry,
        *,
        source_image: Image.Image | None = None,
    ) -> None:
        self._selected_id = entry.id
        try:
            if source_image is not None:
                preview_img = make_thumbnail(source_image, PREVIEW_MAX)
            else:
                with Image.open(self.store.entry_path(entry)) as img:
                    preview_img = make_thumbnail(img, PREVIEW_MAX)
            photo = ImageTk.PhotoImage(preview_img)
        except OSError as error:
            self.preview_label.configure(image="", text=str(error))
            return
        self._thumb_refs.append(photo)
        self.preview_label.configure(image=photo, text="")
        created = entry.created_at.replace("T", " ").split("+")[0][:19]
        self.preview_meta.configure(
            text=f"{entry.filename}\n{created}\n{entry.width}×{entry.height}\n{entry.source}"
        )

    def _select_entry_by_id(self, entry_id: str) -> None:
        for entry in self.store.list_entries():
            if entry.id == entry_id:
                self._select_entry(entry)
                return

    def _copy_entry(self, entry: HistoryEntry) -> None:
        try:
            image = self.store.load_image(entry)
            copy_image_to_clipboard(image)
            self._set_status(
                f"クリップボードへコピーしました: {entry.width}×{entry.height} px"
            )
            self._select_entry(entry)
        except OSError as error:
            messagebox.showerror("クリップボード", str(error))

    def _on_copy_selected(self) -> None:
        if not self._selected_id:
            messagebox.showinfo("クリップボード", "履歴から画像を選択してください。")
            return
        for entry in self.store.list_entries():
            if entry.id == self._selected_id:
                self._copy_entry(entry)
                return

    def run(self) -> int:
        self.root.mainloop()
        return 0


def run_gui(hotkey: str | None = None) -> int:
    key = hotkey or load_hotkey("ctrl+alt+shift+c")
    app = VtvClipApp(key)
    return app.run()