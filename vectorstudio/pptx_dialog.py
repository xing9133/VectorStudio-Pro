"""Desktop entry for the guarded local SVG→PPTX adapter."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog, ttk

from . import pptx_export


class PPTXDialog:
    def __init__(self, parent, snapshot, stem):
        """snapshot(destination) materializes the current, already previewed SVG."""
        work = TemporaryDirectory(prefix="vectorstudio-pptx-dialog-")
        self.svg = Path(work.name) / "preview.svg"
        try:
            snapshot(self.svg)
            self.window = tk.Toplevel(parent)
        except BaseException:
            work.cleanup()
            raise
        self.work = work
        self.previous_grab = parent.grab_current()
        self.stem = stem
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vectorstudio-pptx")
        self.future = None
        root = self.window
        root.title("导出原生 PPTX")
        root.transient(parent)
        root.minsize(570, 210)
        root.columnconfigure(1, weight=1)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.checkout = tk.StringVar(root, os.environ.get("VECTORSTUDIO_CELL_CHECKOUT",""))
        self.python = tk.StringVar(root, os.environ.get("VECTORSTUDIO_CELL_PYTHON",""))
        self.mode = tk.StringVar(root,"complex")
        self.status = tk.StringVar(root, "使用已安装的 cell_su7 本地后端。生成一张新幻灯片，不下载组件、不覆盖文件。")
        self.controls = []
        for i,(label,variable,choose) in enumerate((
                ("cell_su7 源码目录",self.checkout,filedialog.askdirectory),
                ("后端 Python 程序",self.python,filedialog.askopenfilename))):
            ttk.Label(root,text=label).grid(row=i,column=0,sticky="w",padx=8,pady=5)
            entry=ttk.Entry(root,textvariable=variable)
            entry.grid(row=i,column=1,sticky="ew",pady=5)
            action=ttk.Button(root,text="浏览…",command=lambda v=variable,c=choose:self.choose(v,c))
            action.grid(row=i,column=2,padx=8)
            self.controls.extend((entry,action))
        self.export_button=ttk.Button(root,text="预检并保存 PPTX…",command=self.start)
        self.export_button.grid(row=2,column=1,sticky="w",pady=6)
        self.close_button=ttk.Button(root,text="关闭",command=self.close)
        self.close_button.grid(row=2,column=2,padx=8)
        self.controls.append(self.export_button)
        ttk.Label(root,textvariable=self.status,wraplength=535,padding=8,
                  justify="left").grid(row=3,column=0,columnspan=3,sticky="ew")
        ttk.Label(root,text="导出模式").grid(row=4,column=0,sticky="w",padx=8,pady=4)
        mode=ttk.Combobox(root,textvariable=self.mode,values=("complex","standard"),state="readonly")
        mode.grid(row=4,column=1,sticky="ew",pady=4)
        self.controls.append(mode)
        root.grab_set()

    def choose(self, var, confirm):
        if self.future is None:
            val=confirm(parent=self.window)
            if val:
                var.set(val)

    def start(self):
        if self.future is not None:
            return
        checkout,python=(v.get().strip() for v in (self.checkout,self.python))
        mode=self.mode.get()
        if mode=="complex" and (not checkout or not python):
            self.status.set("请选择已安装的源码目录与后端 Python 程序。不会自动安装。")
            return
        name=filedialog.asksaveasfilename(parent=self.window,defaultextension=".pptx",
                    initialfile=self.stem+".pptx",filetypes=[("原生 PowerPoint","*.pptx")],
                    confirmoverwrite=False)
        if not name:
            return
        output=Path(name)
        if output.exists() or output.is_symlink():
            self.status.set("目标已存在，请另取文件名。未覆盖原文件。")
            return

        svg=self.svg
        def run():
            if mode=="standard":
                from .pptx_standard import export
                return export(svg,output)
            runtime=pptx_export.LocalOOXML(Path(checkout).expanduser(),Path(python).expanduser())
            return pptx_export.export(svg,output,runtime)

        self.future=self.pool.submit(run)
        for w in self.controls:
            w.configure(state="disabled")
        self.status.set("正在本机预检并生成原生 PPTX，不会改动 SVG。")
        self.window.after(50, self.poll)

    def poll(self):
        if not self.future.done():
            self.window.after(50,self.poll)
            return
        try:
            r=self.future.result()
        except Exception as exc:
            self.status.set(f"未导出，SVG 保留。\n{exc}")
        else:
            self.status.set(f"已保存 {Path(r['output']).name}：{r['native_objects']} 个原生对象，"
                            f"其中 {r['editable_text_boxes']} 个可编辑文字框。")
        finally:
            self.future=None
            for w in self.controls:
                w.configure(state="readonly" if isinstance(w,ttk.Combobox) else "normal")

    def close(self):
        if self.future is not None:
            self.status.set("本地导出尚未完成，请等待结束再关闭。")
            return False
        self.pool.shutdown(wait=False)
        self.work.cleanup()
        self.window.destroy()
        previous,self.previous_grab=self.previous_grab,None
        if previous is not None and previous.winfo_exists():
            previous.grab_set()
        self.status=self.checkout=self.python=None
        return True
