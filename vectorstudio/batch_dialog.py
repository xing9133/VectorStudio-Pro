"""Tk workflow for a local batch queue. No input or output is sent off-device."""

from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .batch import BatchQueue


class BatchDialog:
    STATES = {"waiting": "等待", "running": "描摹中", "done": "已导出", "failed": "失败", "cancelled": "已取消"}

    def __init__(self, root, quality):
        self.root = root
        self.quality = quality
        self.window = tk.Toplevel(root)
        self.window.title("VectorStudio Pro | 批量转换")
        self.window.geometry("920x490")
        self.window.minsize(650, 400)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.transient(root)
        self.files = []
        self.output = None
        self.queue = None
        self.timer = None
        self.confirmed = tk.BooleanVar(self.window)
        self.notice = tk.StringVar(self.window, value=f"当前预设：{quality}。输出文件不会覆盖。")
        self.folder = tk.StringVar(self.window, value="尚未选择输出目录")

        layout = ttk.Frame(self.window, padding=12)
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(0, weight=1)
        layout.rowconfigure(3, weight=1)
        tools = ttk.Frame(layout)
        tools.grid(row=0, column=0, sticky="ew")
        self.add_button = ttk.Button(tools, text="添加图片", command=self.add_files)
        self.folder_button = ttk.Button(tools, text="选择输出目录", command=self.select_output)
        self.run_button = ttk.Button(tools, text="开始批量转换", command=self.start)
        self.stop_button = ttk.Button(tools, text="取消其余任务", command=self.cancel)
        self.clear_button = ttk.Button(tools, text="清空列表", command=self.clear)
        for button in (self.add_button, self.folder_button, self.run_button,
                       self.stop_button, self.clear_button):
            button.pack(side="left", padx=(0, 5))

        ttk.Label(layout, textvariable=self.folder).grid(row=1, column=0, sticky="w", pady=(5, 0))
        self.confirm = ttk.Checkbutton(
            layout, variable=self.confirmed, command=self.update_controls,
            text="我确认这些都是示意图或流程图，不是原始实验或临床影像")
        self.confirm.grid(row=2, column=0, sticky="w", pady=4)

        rows = ttk.Frame(layout)
        rows.grid(row=3, column=0, sticky="nsew")
        self.rows = ttk.Treeview(rows, columns=("input", "state", "output", "detail"), show="headings")
        for name, label, width in (("input", "输入", 180), ("state", "状态", 80),
                                   ("output", "输出文件", 180), ("detail", "说明", 300)):
            self.rows.heading(name, text=label)
            self.rows.column(name, width=width, minwidth=60)
        scrollbar = ttk.Scrollbar(rows, orient="vertical", command=self.rows.yview)
        self.rows.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.rows.pack(side="left", fill="both", expand=True)
        ttk.Label(layout, textvariable=self.notice).grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.update_controls()
        self.window.wait_visibility()
        self.window.grab_set()

    def update_controls(self):
        active = self.queue is not None and not self.queue.finished
        self.run_button.configure(state="normal" if self.files and self.output
                                  and self.confirmed.get() and not active else "disabled")
        self.stop_button.configure(state="normal" if active else "disabled")
        for button in (self.add_button, self.folder_button, self.clear_button, self.confirm):
            button.configure(state="disabled" if active else "normal")

    def add_files(self):
        entries = filedialog.askopenfilenames(parent=self.window, filetypes=[("PNG/JPG", "*.png *.jpg *.jpeg")])
        if not entries:
            return
        self.files = list(dict.fromkeys([*self.files, *(Path(p).resolve() for p in entries)]))
        self.confirmed.set(False)
        self.queue = None
        self.render()
        self.update_controls()

    def clear(self):
        self.files.clear()
        self.queue = None
        self.confirmed.set(False)
        self.render()
        self.update_controls()

    def select_output(self):
        value = filedialog.askdirectory(parent=self.window, mustexist=True)
        if value:
            self.output = Path(value)
            self.folder.set(str(self.output))
            self.update_controls()

    def start(self):
        if not self.confirmed.get() or not self.files or self.output is None:
            return
        if self.queue is not None and not self.queue.finished:
            return
        try:
            self.queue = BatchQueue(self.files, self.output, self.quality)
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法建立队列", str(exc), parent=self.window)
            return
        self._row_ids = {id(entry): str(i) for i, entry in enumerate(self.queue.entries)}
        self.render()
        self.update_controls()
        self.tick()

    def tick(self):
        self.timer = None
        entry = self.queue.tick()
        if entry is not None:
            self.rows.item(self._row_ids[id(entry)], values=self.entry_values(entry))
            self.summary()
        if not self.queue.finished:
            self.timer = self.window.after(80, self.tick)
        else:
            self.update_controls()

    @classmethod
    def entry_values(cls, entry):
        return (entry.source.name, cls.STATES[entry.state], entry.target.name,
                entry.detail.replace("\n", " ")[:240])

    def render(self):
        for item in self.rows.get_children():
            self.rows.delete(item)
        if self.queue is not None:
            for index, entry in enumerate(self.queue.entries):
                self.rows.insert("", "end", iid=str(index), values=self.entry_values(entry))
        else:
            for index, file in enumerate(self.files):
                self.rows.insert("", "end", iid=str(index), values=(file.name, "等待", "", ""))
        self.summary()

    def summary(self):
        if self.queue is None:
            self.notice.set(f"已选择 {len(self.files)} 张，当前预设：{self.quality}。")
        else:
            counts = {state: sum(entry.state == state for entry in self.queue.entries) for state in self.STATES}
            self.notice.set("　".join(f"{label} {counts[state]}" for state, label in self.STATES.items()))

    def cancel(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        if self.queue is not None:
            self.queue.cancel()
        self.render()
        self.update_controls()

    def close(self):
        self.cancel()
        self.window.destroy()
