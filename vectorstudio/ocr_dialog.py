"""Desktop review for independent, offline SVG text layers."""

from concurrent.futures import Future
from math import ceil, floor
from pathlib import Path
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from .labels import LANGUAGES, _valid_label, scan_labels, validate_regions, write_label_layer


class OcrDialog:
    def __init__(self, parent, source, image, source_digest):
        self.source = source.resolve(strict=True)
        self.image = image
        self.source_digest = source_digest
        self.draft = None
        self.timer = None
        self.future = None
        self.regions = []
        self.drag_start = None
        self.transform = None
        self.window = w = tk.Toplevel(parent)
        w.title("离线文字识别与校对")
        w.geometry("900x520")
        w.minsize(760, 450)
        w.transient(parent)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.columnconfigure(0, weight=1, uniform="ocr")
        w.columnconfigure(1, weight=1, uniform="ocr")
        w.rowconfigure(1, weight=1)
        self.language = tk.StringVar(w, value="chi_sim+eng")
        self.status = tk.StringVar(w, value="仅在本机识别。导出独立文本层，不覆盖或移除原图文字。")
        self.text = tk.StringVar(w)
        self.reviewed = tk.BooleanVar(w)
        self.region_mode = tk.BooleanVar(w)

        toolbar = ttk.Frame(w, padding=10)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(toolbar, text="语言：").pack(side="left")
        self.lang = ttk.Combobox(toolbar, values=LANGUAGES, textvariable=self.language,
                                 state="readonly", width=14)
        self.lang.pack(side="left")
        self.scan_button = ttk.Button(toolbar, text="开始本机识别", command=self.scan)
        self.scan_button.pack(side="left", padx=6)
        self.region_toggle = ttk.Checkbutton(toolbar, text="框选文字区", variable=self.region_mode,
                                             command=self.toggle_regions)
        self.region_toggle.pack(side="left", padx=4)
        self.clear_regions_button = ttk.Button(toolbar, text="清空框选", command=self.clear_regions)
        self.clear_regions_button.pack(side="left", padx=4)
        ttk.Button(toolbar, text="关闭", command=self.close).pack(side="right")

        self.preview = tk.Canvas(w, background="#eef0f3", highlightthickness=0)
        self.preview.grid(row=1, column=0, sticky="nsew", padx=10)
        self.preview.bind("<Configure>", lambda _: self.draw_preview())
        self.preview.bind("<ButtonPress-1>", self.start_region)
        self.preview.bind("<B1-Motion>", self.preview_region)
        self.preview.bind("<ButtonRelease-1>", self.finish_region)
        review = ttk.Frame(w)
        review.grid(row=1, column=1, sticky="nsew", padx=(0, 10))
        review.columnconfigure(0, weight=1)
        review.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(review, columns=("text", "confidence"), show="headings",
                                  selectmode="browse", height=8)
        self.table.heading("text", text="识别文字")
        self.table.heading("confidence", text="置信度")
        self.table.column("text", width=170)
        self.table.column("confidence", width=70, stretch=False)
        self.table.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(review, command=self.table.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=sb.set)
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.entry = ttk.Entry(review, textvariable=self.text, state="disabled")
        self.entry.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.entry.bind("<Return>", lambda _: self.apply())
        buttons = ttk.Frame(review)
        buttons.grid(row=2, column=0, sticky="w", pady=4)
        self.apply_button = ttk.Button(buttons, text="应用校正", command=self.apply, state="disabled")
        self.apply_button.pack(side="left")
        self.drop_button = ttk.Button(buttons, text="移除该候选", command=self.drop, state="disabled")
        self.drop_button.pack(side="left", padx=4)
        self.confirm = ttk.Checkbutton(review, text="我已核对保留的文字", variable=self.reviewed,
                                       command=self.refresh_export, state="disabled")
        self.confirm.grid(row=3, column=0, sticky="w", pady=3)
        self.save_button = ttk.Button(review, text="导出独立 SVG 文字层", command=self.save,
                                      state="disabled")
        self.save_button.grid(row=4, column=0, sticky="w")
        ttk.Label(w, textvariable=self.status, padding=10, wraplength=730).grid(
            row=2, column=0, columnspan=2, sticky="ew")
        self.text.trace_add("write", self.on_edit)
        w.grab_set()

    def toggle_regions(self):
        self.preview.configure(cursor="crosshair" if self.region_mode.get() else "")
        self.draw_preview()
        if self.region_mode.get():
            self.status.set("在原图上拖出一个或多个不重叠的文字框，然后点击开始识别。")
        else:
            self.status.set("本次识别将使用整图。再次勾选可恢复现有框选。")

    def clear_regions(self):
        if self.future is None:
            self.regions.clear()
            self.draw_preview()
            self.status.set("已清空框选。取消勾选可识别整图。")

    def start_region(self, event):
        if self.future is not None or not self.region_mode.get() or self.transform is None:
            return
        left, top, sx, sy = self.transform
        if left <= event.x <= left + sx*self.image.width and top <= event.y <= top + sy*self.image.height:
            self.drag_start = (event.x, event.y, self.transform)

    def preview_region(self, event):
        if self.drag_start is not None:
            x, y, _ = self.drag_start
            self.preview.delete("region-drag")
            self.preview.create_rectangle(x, y, event.x, event.y, outline="#c65b12", width=2,
                                          dash=(3, 2), tags="region-drag")

    def finish_region(self, event):
        if self.drag_start is None:
            return
        ax, ay, transform = self.drag_start
        self.drag_start = None
        self.preview.delete("region-drag")
        if transform != self.transform:
            self.status.set("预览尺寸已变动，请重新框选。")
            return
        left, top, sx, sy = transform
        x1 = max(0, floor((min(ax, event.x)-left) / sx))
        y1 = max(0, floor((min(ay, event.y)-top) / sy))
        x2 = min(self.image.width, ceil((max(ax, event.x)-left) / sx))
        y2 = min(self.image.height, ceil((max(ay, event.y)-top) / sy))
        try:
            self.regions = validate_regions([*self.regions, (x1, y1, x2-x1, y2-y1)], self.image.size)
        except ValueError as exc:
            self.status.set(str(exc))
        else:
            self.draw_preview()
            self.status.set(f"已框选 {len(self.regions)} 个区域。开始识别后应用；目前候选不变。")

    def scan(self):
        if self.future is not None:
            return
        if self.region_mode.get() and not self.regions:
            self.status.set("请先框选文字区，或取消勾选来识别整图。")
            return
        boxes = tuple(self.regions) if self.region_mode.get() else ()
        if self.draft is not None and self.draft["labels"] and not messagebox.askyesno(
                "重新识别", "放弃当前文字校对并重新识别？", parent=self.window):
            return
        self.draft = None
        if rows := self.table.get_children():
            self.table.delete(*rows)
        self.reviewed.set(False)
        self.select()
        self.refresh_export()
        self.scan_button.configure(state="disabled")
        self.lang.configure(state="disabled")
        self.region_toggle.configure(state="disabled")
        self.clear_regions_button.configure(state="disabled")
        self.drag_start = None
        self.preview.delete("region-drag")
        self.status.set("正在本机识别。关闭窗口不会输出文件；后台识别将自行结束。")
        future = self.future = Future()
        source, language = self.source, self.language.get()

        def run():
            try:
                future.set_result(scan_labels(source, language=language, regions=boxes))
            except Exception as exc:
                future.set_exception(exc)

        Thread(target=run, daemon=True, name="vectorstudio-ocr").start()
        self.timer = self.window.after(75, self.poll)

    def poll(self):
        self.timer = None
        if not self.future.done():
            self.timer = self.window.after(75, self.poll)
            return
        try:
            draft = self.future.result()
            if draft["source"]["sha256"] != self.source_digest:
                raise ValueError("原图发生变化。请关闭校对窗口并重新导入。")
            self.draft = draft
            for i, label in enumerate(self.draft["labels"]):
                self.table.insert("", "end", iid=str(i), values=(label["text"], label["confidence"]))
            n = len(self.draft["labels"])
            self.status.set(f"检出 {n} 项。请逐项核对及修正。" if n else "未识别出文字。请检查语言和清晰度。")
        except Exception as exc:
            self.status.set(f"本机识别失败：{exc}")
        finally:
            self.future = None
            self.scan_button.configure(state="normal")
            self.lang.configure(state="readonly")
            self.region_toggle.configure(state="normal")
            self.clear_regions_button.configure(state="normal")
            self.refresh_export()

    def selected(self):
        selection = self.table.selection()
        return int(selection[0]) if self.draft and selection else None

    def select(self, _event=None):
        index = self.selected()
        label = self.draft["labels"][index] if index is not None else None
        self.text.set(label["text"] if label else "")
        state = "normal" if label else "disabled"
        for control in (self.entry, self.apply_button, self.drop_button):
            control.configure(state=state)
        self.draw_preview()

    def draw_preview(self):
        canvas = self.preview
        canvas.delete("all")
        size = (max(1, canvas.winfo_width() - 20), max(1, canvas.winfo_height() - 20))
        render = self.image.copy()
        render.thumbnail(size, Image.Resampling.LANCZOS)
        card = Image.new("RGBA", render.size, "white")
        card.alpha_composite(render)
        self.photo = ImageTk.PhotoImage(card, master=self.window)
        left, top = (canvas.winfo_width() - render.width) // 2, (canvas.winfo_height() - render.height) // 2
        canvas.create_image(left, top, image=self.photo, anchor="nw")
        sx, sy = render.width / self.image.width, render.height / self.image.height
        self.transform = (left, top, sx, sy)
        if self.region_mode.get():
            for x, y, w, h in self.regions:
                canvas.create_rectangle(left+x*sx, top+y*sy, left+(x+w)*sx, top+(y+h)*sy,
                                        outline="#c65b12", width=2, tags="roi-box")
        index = self.selected()
        if index is not None:
            x, y, w, h = self.draft["labels"][index]["box"]
            canvas.create_rectangle(left+x*sx, top+y*sy, left+(x+w)*sx, top+(y+h)*sy,
                                    outline="#175cff", width=2, tags="label-box")

    def dirty(self):
        index = self.selected()
        return index is not None and self.text.get() != self.draft["labels"][index]["text"]

    def on_edit(self, *_):
        if self.dirty():
            self.reviewed.set(False)
        self.refresh_export()

    def refresh_export(self):
        ready = bool(self.table.get_children()) and not self.dirty()
        self.confirm.configure(state="normal" if ready else "disabled")
        self.save_button.configure(state="normal" if ready and self.reviewed.get() else "disabled")

    def apply(self):
        index = self.selected()
        if index is None:
            return
        label = self.draft["labels"][index]
        try:
            edited, _ = _valid_label({**label, "text": self.text.get()}, self.image.size)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        label["text"] = edited
        self.table.set(str(index), "text", edited)
        self.reviewed.set(False)
        self.text.set(edited)
        self.status.set("已应用校正。请核对余下文字后确认。")

    def drop(self):
        index = self.selected()
        if index is not None:
            self.table.delete(str(index))
            self.reviewed.set(False)
            self.select()
            self.refresh_export()

    def save(self):
        if not self.reviewed.get() or self.dirty() or not self.table.get_children():
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".svg",
                                           filetypes=[("独立文字 SVG", "*.svg")], confirmoverwrite=False,
                                           initialfile=self.source.stem + "-labels.svg")
        if not path:
            return
        data = {**self.draft, "reviewed": True,
                "labels": [self.draft["labels"][int(i)] for i in self.table.get_children()]}
        try:
            result = write_label_layer(self.source, data, Path(path))
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.set(f"未导出：{exc}")
        else:
            self.status.set(f"已保存独立文字层（{result['labels']} 项）。原图未改动。")

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.window.destroy()
