"""Local desktop shell for comparing a diagram and its actual SVG render."""

import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, simpledialog

from PIL import Image, ImageTk

from .desktop_job import TraceJob
from .engine import PRESETS, read_diagram
from .engine_ids import ENGINES,CODEX_ENGINE,FUSION_ENGINE


def _digest(path):
    # Import OCR/label helpers only when a source image is selected.
    from .labels import _digest as digest
    return digest(path)

DEFAULT_ENGINE = "cell-precision-64"


def discover_codex_options(*, runtime_root=None):
    """Reuse explicitly configured local runtimes and a native Codex CLI."""
    if runtime_root is None:
        runtime_root = discover_runtime_root("free")
    checkout = os.environ.get("VECTORSTUDIO_FREE_CHECKOUT")
    if not checkout and runtime_root:
        checkout = str(runtime_root / "Free-Svg")
    if not checkout:
        checkout = str(Path.home() / "VectorStudio-Runtimes" / "Free-Svg")
    checkout_path = Path(checkout).expanduser()
    if not checkout_path.is_dir() or not (checkout_path / "scripts" / "local_runtime.py").is_file():
        return None
    data_home = os.environ.get("FREE_SVG_HOME")
    if not data_home:
        data_home = str((runtime_root or Path.home() / "VectorStudio-Runtimes") / "free-svg-home")
    data_path = Path(data_home).expanduser()
    python = data_path / "venvs" / "free-svg" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        return None

    candidates = []
    configured = os.environ.get("VECTORSTUDIO_CODEX_EXE")
    if configured:
        candidates.append(Path(configured).expanduser())
    found = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if found:
        candidates.append(Path(found))
    if os.name == "nt":
        npm = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor"
        candidates.extend(npm.glob("*/bin/codex.exe"))
    binary = next((p for p in candidates if p.is_file()), None)
    if binary is None:
        return None
    return binary, checkout_path, data_path, python


def discover_runtime_root(component=None):
    """Find independent Cell/Free-Svg roots without executing their programs."""
    from .runtime_settings import discover_root
    anchor = sys.executable if getattr(sys, "frozen", False) else __file__
    return discover_root(anchor, component=component)


class Desktop:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.source = None
        self.source_digest = None
        self.region_ocr_dialog = None
        self.region_trace_dialog = None
        self.job = None
        self.batch_dialog = None
        self.ocr_dialog = None
        self.pptx_dialog = None
        self.editor_dialog = None
        self.ai_draw_dialog = None
        self.quality_dialog = None
        self.timer = None
        self.images = [None, None]
        self.photos = [None, None]
        from .preview_surface import Surface,IdleRedraw
        self.surfaces=[Surface(),Surface()]
        self.redraws=[IdleRedraw(root,lambda i=i:self.draw(i)) for i in range(2)]
        self.quality = tk.StringVar(root, value="style")
        self.engine_choice = tk.StringVar(root, value=DEFAULT_ENGINE)
        runtime_root = discover_runtime_root("cell")
        free_root = discover_runtime_root("free")
        self.codex_options = discover_codex_options(runtime_root=free_root)
        self.cell_checkout = os.environ.get("VECTORSTUDIO_CELL_CHECKOUT") or (str(runtime_root / "cell-su7free") if runtime_root else None)
        cell_python = runtime_root / "cell-python" / ("Scripts/python.exe" if os.name == "nt" else "bin/python") if runtime_root else None
        self.cell_python = os.environ.get("VECTORSTUDIO_CELL_PYTHON") or (str(cell_python) if cell_python and cell_python.is_file() else None)
        from .runtime_settings import load,merge_discovered,cell_python_candidates,existing as path_exists
        existing=self.codex_options
        self.runtime_values={"cell_checkout":self.cell_checkout or "","cell_python":self.cell_python or "",
            "free_checkout":os.environ.get("VECTORSTUDIO_FREE_CHECKOUT") or (str(existing[1]) if existing else str(free_root/"Free-Svg") if free_root else ""),
            "free_home":os.environ.get("FREE_SVG_HOME") or (str(existing[2]) if existing else str(free_root/"free-svg-home") if free_root else ""),
            "codex":os.environ.get("VECTORSTUDIO_CODEX_EXE") or (str(existing[0]) if existing else shutil.which("codex.exe" if os.name=="nt" else "codex") or "")}
        settings_error=False
        try:self.runtime_values=merge_discovered(self.runtime_values,load())
        except (OSError,ValueError):settings_error=True
        if not self.runtime_values["cell_python"]:
            found=next((p for p in cell_python_candidates(self.runtime_values["cell_checkout"]) if path_exists(p,"file")),None)
            if found:self.runtime_values["cell_python"]=str(found)
        self.apply_runtime_settings(self.runtime_values,announce=False)
        self.runtime_dialog=None
        self.diagram_confirmed = tk.BooleanVar(root)
        self.status = tk.StringVar(root, value="选择 PNG 或 JPG 图示开始。默认离线；AI 仅在明确授权时发送。")
        self.source_label = tk.StringVar(root, value="尚未导入")
        if settings_error:self.status.set("本地设置文件无效，未覆盖原设置；请在运行环境中重新核对。")
        from . import ui_theme as theme
        theme.install(root)
        self.theme=theme
        # A usable offline default. Configuring an AI account must never
        # silently switch the primary action to a remote provider.
        self.engine_choice.set(DEFAULT_ENGINE)
        if not settings_error and not self.runtime_available["cell"]:
            self.status.set("默认 Cell Precision 64 尚需配置运行环境；可手动选择 Free-Svg。全图 OCR 不自动执行。")
        root.title("VectorStudio Pro | 科研图形重建")
        from .dpi import window_size
        screen=(root.winfo_screenwidth(),root.winfo_screenheight());size=window_size(screen,(1280,800),(1024,640))
        root.geometry(f"{size[0]}x{size[1]}");root.minsize(min(1024,size[0]),min(640,size[1]))
        root.columnconfigure(1,weight=1)
        root.rowconfigure(0,weight=1)
        root.protocol("WM_DELETE_WINDOW",self.close)

        sidebar=ttk.Frame(root,style="Nav.TFrame",padding=(14,22))
        sidebar.grid(row=0,column=0,sticky="ns")
        ttk.Label(sidebar,text="VECTORSTUDIO",style="Brand.TLabel").pack(anchor="w")
        ttk.Label(sidebar,text="PRO  /  科研图形工作站",style="Nav.TLabel").pack(anchor="w",pady=(4,25))
        def nav(text,fn):
            btn=ttk.Button(sidebar,text=text,command=fn,style="Nav.TButton")
            btn.pack(fill="x",pady=2)
            return btn
        ttk.Label(sidebar,text="  工作区",style="Nav.TLabel").pack(anchor="w",pady=(0,6))
        self.project_button=nav("打开项目…",self.open_project)
        nav("打开已有 SVG…",self.open_existing_svg)
        ttk.Label(sidebar,text="  设置",style="Nav.TLabel").pack(anchor="w",pady=(22,5))
        self.engine_config=nav("运行环境与 AI 设置",self.configure_engine)
        nav("快速入门",self.show_guide)
        ttk.Label(sidebar,text="本地优先 · 免费基础功能\nAI 服务额度由用户账户决定",style="Nav.TLabel",justify="left").pack(side="bottom",anchor="w",pady=8)

        workspace=ttk.Frame(root,padding=(22,17))
        workspace.grid(row=0,column=1,sticky="nsew")
        workspace.columnconfigure(0,weight=1);workspace.rowconfigure(3,weight=1)
        header=ttk.Frame(workspace);header.grid(row=0,column=0,sticky="ew",pady=(0,14))
        header.columnconfigure(0,weight=1)
        ttk.Label(header,text="高保真矢量复刻",style="Title.TLabel").grid(row=0,column=0,sticky="w")
        ttk.Label(header,text="整图或框选复刻  →  对象编辑  →  SVG / PPTX / PDF",style="Muted.TLabel").grid(row=1,column=0,sticky="w",pady=(5,0))
        self.open_button=ttk.Button(header,text="导入 PNG/JPG",command=self.choose_source,style="Primary.TButton")
        self.open_button.grid(row=0,column=1,rowspan=2,sticky="e",padx=(12,0))

        controls=ttk.Frame(workspace,style="Card.TFrame",padding=(14,11))
        controls.grid(row=1,column=0,sticky="ew",pady=(0,10));controls.columnconfigure(4,weight=1)
        ttk.Label(controls,text="当前文件",style="CardTitle.TLabel").grid(row=0,column=0,sticky="w")
        ttk.Label(controls,textvariable=self.source_label,style="CardMuted.TLabel",wraplength=520).grid(row=0,column=1,columnspan=4,sticky="w",padx=12)
        ttk.Label(controls,text="复刻引擎",style="Card.TLabel").grid(row=1,column=0,sticky="w",pady=(10,0))
        self.engine_picker=ttk.Combobox(controls,textvariable=self.engine_choice,values=(DEFAULT_ENGINE,"free-svg"),state="readonly",width=23)
        self.engine_picker.grid(row=1,column=1,sticky="w",padx=(12,8),pady=(10,0))
        self.engine_picker.bind("<<ComboboxSelected>>",self.engine_changed)
        self.preset_label=ttk.Label(controls,text="预设",style="Card.TLabel")
        self.preset_label.grid(row=1,column=2,sticky="e",padx=(0,8),pady=(10,0))
        self.preset=ttk.Combobox(controls,textvariable=self.quality,values=PRESETS,state="readonly",width=12)
        self.preset.grid(row=1,column=3,sticky="w",pady=(10,0))
        self.confirm=ttk.Checkbutton(controls,text="确认仅处理示意图，不是原始实验或临床影像",variable=self.diagram_confirmed,command=self.enable_start,style="Card.TCheckbutton")
        self.confirm.grid(row=2,column=0,columnspan=5,sticky="w",pady=(9,0))

        actions=ttk.Frame(workspace);actions.grid(row=2,column=0,sticky="ew",pady=(0,10))
        self.start_button=ttk.Button(actions,text="开始复刻",command=self.start,state="disabled",style="Primary.TButton")
        self.start_button.pack(side="left")
        self.cancel_button=ttk.Button(actions,text="取消",command=self.cancel,state="disabled");self.cancel_button.pack(side="left",padx=5)
        self.editor_button=ttk.Button(actions,text="局部精修…",command=self.open_editor,state="disabled");self.editor_button.pack(side="right")
        self.objects_button=ttk.Button(actions,text="独立对象识别…",command=lambda:self.open_ai_drawing(current=True),state="disabled");self.objects_button.pack(side="right",padx=3)
        self.save_button=ttk.Button(actions,text="保存 SVG",command=self.choose_destination,state="disabled");self.save_button.pack(side="right",padx=4)
        body=ttk.Frame(workspace);body.grid(row=3,column=0,sticky="nsew")
        body.rowconfigure(0,weight=1);self.canvases=[]
        for i,(title,desc) in enumerate((("01  原始图形","参考图 · 不修改原始文件"),("02  矢量结果","实际 SVG 渲染 · 可进一步编辑"))):
            body.columnconfigure(i,weight=1,uniform="preview")
            pane=ttk.Frame(body,style="Card.TFrame",padding=10)
            pane.grid(row=0,column=i,sticky="nsew",padx=(0,6) if i==0 else (6,0))
            ttk.Label(pane,text=title,style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(pane,text=desc,style="CardMuted.TLabel").pack(anchor="w",pady=(3,9))
            canvas=tk.Canvas(pane,background=theme.CANVAS,width=250,height=170,highlightthickness=0)
            canvas.pack(fill="both",expand=True)
            self.canvases.append(canvas)
            canvas.bind("<Configure>",lambda _event,slot=i:self.redraws[slot].request())
            if i==0:canvas.bind("<Double-Button-1>",lambda _:self.choose_source() if self.timer is None else None)
        bottom=ttk.Frame(workspace);bottom.grid(row=4,column=0,sticky="ew",pady=(12,0))
        self.region_trace_button=ttk.Button(actions,text="框选区域复刻…",command=self.open_region_trace,state="disabled");self.region_trace_button.pack(side="left",padx=5)
        self.pptx_button=ttk.Button(bottom,text="专业导出…",command=self.open_pptx,state="disabled",style="Primary.TButton");self.pptx_button.pack(side="right")
        footer=ttk.Frame(workspace);footer.grid(row=5,column=0,sticky="ew",pady=(9,0))
        footer.columnconfigure(0,weight=1)
        ttk.Label(footer,textvariable=self.status,style="Muted.TLabel",wraplength=680).grid(row=0,column=0,sticky="w")
        self.progress=ttk.Progressbar(footer,mode="indeterminate",length=100)
        self.engine_changed()
        root.bind("<Control-o>",lambda _:self.choose_source() if self.timer is None else None)

    def enable_start(self):
        if self.source and self.diagram_confirmed.get() and self.timer is None:
            self.start_button.configure(state="normal")
        else:
            self.start_button.configure(state="disabled")

        region_eligible = self.source and self.diagram_confirmed.get() and self.timer is None
        self.region_trace_button.configure(state="normal" if region_eligible else "disabled")

    def engine_changed(self, _event=None):
        if self.engine_choice.get() != "free-svg":
            self.quality.set("style")
            self.preset.configure(state="disabled");self.preset.grid_remove();self.preset_label.grid_remove()
        else:
            self.preset.configure(state="readonly");self.preset.grid();self.preset_label.grid()
        self.enable_start()
        if self.engine_choice.get()==DEFAULT_ENGINE and not self.runtime_available["cell"]:
            self.status.set("默认 Cell Precision 64 需要独立运行环境；可手动选择 Free-Svg。")

    def apply_runtime_settings(self,values,*,announce=True):
        from .runtime_settings import status,free_python
        self.runtime_values=dict(values)
        self.cell_checkout=values.get("cell_checkout") or None
        self.cell_python=values.get("cell_python") or None
        available=status(values)
        self.runtime_available=available
        self.codex_options=(Path(values["codex"]),Path(values["free_checkout"]),Path(values["free_home"]),free_python(values)) if available["codex"] and available["ocr"] else None
        if getattr(self,"ai_draw_dialog",None) is not None:
            self.ai_draw_dialog.configured_codex=values.get("codex","")
        if announce:self.status.set("运行路径已保存；版本与账户仍需实际检查。")

    def configure_engine(self):
        if self.timer is not None:return
        from .runtime_settings import RuntimeDialog
        if self.runtime_dialog is not None and self.runtime_dialog.window.winfo_exists():
            self.runtime_dialog.window.lift();return
        self.runtime_dialog=RuntimeDialog(self.root,self.runtime_values,self.apply_runtime_settings)

    def show_guide(self):
        w=tk.Toplevel(self.root);w.title("快速入门 · VectorStudio Pro");w.transient(self.root)
        frame=ttk.Frame(w,padding=20);frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="四步完成科研图重建",style="Title.TLabel").pack(anchor="w",pady=(0,10))
        for title,desc in (("01  导入图形","选择 PNG / JPG 科研示意图，核对图像用途。原始实验影像不适用。"),
                           ("02  高保真复刻","默认 Cell Precision 64；未配置时提示安装，不静默切换。Free-Svg 可手动选择。"),
                           ("03  独立对象与局部精修","点击独立对象识别或局部精修；也可直接框选区域复刻。文字恢复在编辑器内按需运行，AI 须授权。"),
                           ("04  保存与导出","保存可编辑 SVG 或使用专业导出。复杂对象仍需检查提取完整性。")):
            card=ttk.Frame(frame,style="Card.TFrame",padding=12);card.pack(fill="x",pady=4)
            ttk.Label(card,text=title,style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card,text=desc,style="CardMuted.TLabel",wraplength=510).pack(anchor="w",pady=(4,0))
        ttk.Label(frame,text="基础功能无需登录。外部 AI 可能消耗账户额度。",style="Muted.TLabel").pack(anchor="w",pady=8)
        ttk.Button(frame,text="开始使用",command=w.destroy,style="Primary.TButton").pack(anchor="e")

    def configure_codex(self):
        if self.codex_options:
            binary, checkout, home, python = self.codex_options
            try:
                from .codex_skill import doctor
                doctor(binary)
                from .ocr import LocalRuntime
                LocalRuntime(checkout, home, python)
            except Exception as exc:
                self.codex_options = None
                messagebox.showerror("Codex 环境检查", str(exc)[:600], parent=self.root)
                return False
            self.status.set(f"Codex 已自动配置：{binary.name}；图像仅在逐次授权后发送。")
            return True
        binary=filedialog.askopenfilename(parent=self.root,title="选择本机 Codex 原生可执行文件")
        if not binary:
            return False
        checkout=filedialog.askdirectory(parent=self.root,title="选择固定版本 Free-Svg 仓库")
        if not checkout:
            return False
        home=filedialog.askdirectory(parent=self.root,title="选择已准备的 Free-Svg 运行目录")
        if not home:
            return False
        rel=Path("Scripts/python.exe") if os.name=="nt" else Path("bin/python")
        python=Path(home)/"venvs/free-svg"/rel
        if not python.is_file():
            messagebox.showerror("运行环境未准备","找不到 Free-Svg 的 Python。请先完成依赖安装。",parent=self.root)
            return False
        self.codex_options=(binary,checkout,home,python)
        self.runtime_values.update(codex=binary,free_checkout=checkout,free_home=home)
        self.status.set("Codex 已选择；实际启动时核验 CLI、固定版本和运行环境。")
        return True

    def check_cell_paths(self):
        from .runtime_settings import status
        self.runtime_available=status(self.runtime_values)
        return self.runtime_available["cell"]

    def configure_cell(self):
        from .runtime_settings import cell_python_candidates,status,save
        checkout = filedialog.askdirectory(parent=self.root, title="选择固定版本的 cell-su7free 仓库")
        if not checkout:
            return False
        if not (Path(checkout)/"app.py").is_file():
            messagebox.showerror("运行环境未准备","所选目录缺少 app.py，请选择 Cell 源码目录。",parent=self.root)
            return False
        python=next((str(p) for p in cell_python_candidates(checkout) if p.is_file()),None)
        if not python:
            python = filedialog.askopenfilename(parent=self.root, title="选择独立环境的 Python 可执行文件")
        if not python:
            return False
        values=dict(self.runtime_values,cell_checkout=checkout,cell_python=python)
        if not status(values)["cell"]:
            messagebox.showerror("运行环境未准备","找不到 Cell 源码或 Python 文件。",parent=self.root)
            return False
        self.apply_runtime_settings(values,announce=False)
        try:
            save(values)
        except (OSError,ValueError) as exc:
            self.status.set("本次可使用已选环境，但保存失败："+str(exc)[:200])
        else:
            self.status.set("已保存独立引擎环境；启动转换时仍核验固定版本。")
        return True

    def open_ocr(self):
        if not self.source or not self.diagram_confirmed.get() or self.timer is not None:return
        if self.ocr_dialog is not None and self.ocr_dialog.window.winfo_exists():
            self.ocr_dialog.window.lift();return
        from .ocr_dialog import OCRDialog
        from tempfile import TemporaryDirectory
        # Bind the actual finished trace, not the currently selected engine.
        # A manual-only session needs neither Cell nor OCR dependencies.
        engine=self.job.engine if self.job and self.images[1] is not None else self.engine_choice.get()
        if engine==FUSION_ENGINE and self.job and self.job.result:
            winner=(self.job.result.get("fusion") or {}).get("winner")
            if winner in ENGINES:engine=winner
        if engine==CODEX_ENGINE:engine="cell-precision"
        try:
            base=None
            if self.job and self.images[1] is not None:
                with TemporaryDirectory() as folder:
                    p=Path(folder)/"trace.svg";self.job.export(p);base=p.read_bytes()
            self.ocr_dialog=OCRDialog(self.root,self.source,self.images[0],self.quality.get(),
                engine=engine,cell_checkout=self.cell_checkout,cell_python=self.cell_python,
                free_checkout=self.runtime_values.get("free_checkout") or None,
                free_home=self.runtime_values.get("free_home") or None,copy_source=True,base_svg=base)
            self.ocr_dialog.window.lift();self.ocr_dialog.window.grab_set()
        except Exception as exc:messagebox.showerror("无法打开文字工作台",str(exc)[:400],parent=self.root)

    def open_region_trace(self):
        if not self.source or not self.diagram_confirmed.get() or self.timer is not None:return
        if self.region_trace_dialog is not None and self.region_trace_dialog.window.winfo_exists():
            self.region_trace_dialog.window.lift();return
        if not (self.cell_checkout and self.cell_python and Path(self.cell_checkout).is_dir() and Path(self.cell_python).is_file()):
            if not self.configure_cell():return
        try:
            from .cell_engine import LocalCellRuntime
            from .region_trace_dialog import RegionTraceDialog
            from .editor_dialog import EditorDialog
            if _digest(self.source)!=self.source_digest:raise ValueError("原图已变化，请重新导入。")
            runtime=LocalCellRuntime(self.cell_checkout,self.cell_python)
            def edit(doc,ref):
                if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
                    self.status.set("请先保存并关闭已有编辑器。");return False
                self.editor_dialog=EditorDialog(self.root,ref,None,"Region-object",document=doc)
                return True
            def assemble(result):
                if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
                    self.status.set("请先保存并关闭已有编辑器。");return False
                from .mixed_reconstruction import new_document,add_region
                original=self.images[0].copy();doc=new_document(original.size)
                if result is not None:add_region(doc,original,result,confirmed=True)
                self.editor_dialog=EditorDialog(self.root,original,None,"Mixed-assembly",document=doc,region_runtime_paths=(self.cell_checkout,self.cell_python))
                if result is not None:self.editor_dialog.saved_state=b""
                return True
            self.region_trace_dialog=RegionTraceDialog(self.root,self.images[0],runtime,edit,on_assemble=assemble)
        except Exception as exc:messagebox.showerror("区域复刻未启动",str(exc)[:400],parent=self.root)

    def open_region_ocr(self):
        if not self.source or not self.diagram_confirmed.get() or self.timer is not None:
            return
        from .region_ocr_dialog import OcrDialog
        try:
            if self.region_ocr_dialog is None or not self.region_ocr_dialog.window.winfo_exists():
                self.region_ocr_dialog = OcrDialog(self.root, self.source, self.images[0], self.source_digest)
            self.region_ocr_dialog.window.lift()
            self.region_ocr_dialog.window.grab_set()
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法打开框选 OCR", str(exc), parent=self.root)

    def draw(self, slot):
        self.redraws[slot].cancel()
        canvas = self.canvases[slot]
        canvas.delete("all")
        if self.images[slot] is None:
            self.photos[slot] = None;self.surfaces[slot].clear()
            w,h=canvas.winfo_width(),canvas.winfo_height()
            if min(w,h)>40:
                cx,cy=w/2,h/2
                canvas.create_rectangle(cx-23,cy-56,cx+23,cy-18,outline="#9aacc2",width=2)
                canvas.create_line(cx-15,cy-27,cx-2,cy-40,cx+8,cy-31,cx+17,cy-45,fill="#9aacc2",width=2)
                canvas.create_text(cx,cy+4,text="导入科研示意图" if slot==0 else "等待生成矢量结果",fill=self.theme.INK,font=("TkDefaultFont",12,"bold"))
                canvas.create_text(cx,cy+29,text="双击此处或使用导入按钮" if slot==0 else "选择引擎后点击开始描摹",fill=self.theme.MUTED,font=("TkDefaultFont",9),width=max(40,w-20))
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        image=self.images[slot]
        # Never upscale a thumbnail. Cache the exact PIL thumbnail request.
        photo=self.surfaces[slot].thumbnail(image,(max(1,width-20),max(1,height-20)),self.root)
        self.photos[slot] = photo
        canvas.create_image(width // 2, height // 2, image=photo)

    def open_batch(self):
        if self.timer is not None:return
        if self.batch_dialog is None or not self.batch_dialog.window.winfo_exists():
            from .batch_dialog import BatchDialog
            self.batch_dialog = BatchDialog(self.root, self.quality.get())
        self.batch_dialog.window.lift()

    def choose_source(self):
        source = filedialog.askopenfilename(parent=self.root,
                                           filetypes=[("PNG / JPG 图示", "*.png *.jpg *.jpeg")])
        if not source:
            return
        try:
            self.set_source(Path(source))
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法导入", str(exc), parent=self.root)

    def set_source(self, source: Path):
        if self.timer is not None:
            raise ValueError("当前任务尚未结束，请先取消或等待本次转换完成。")
        digest = _digest(source)
        original = read_diagram(source)
        if _digest(source) != digest:
            raise ValueError("导入时原图发生变化，请重新导入。")
        if self.job:
            self.job.close()
            self.job = None
        self.source = source
        self.source_digest = digest
        self.images[:] = [original, None]
        self.diagram_confirmed.set(False)
        self.source_label.set(f"{source.name}   ·   {original.width} × {original.height}")
        self.save_button.configure(state="disabled")
        self.pptx_button.configure(state="disabled")
        self.editor_button.configure(state="disabled")
        self.objects_button.configure(state="disabled")
        self.enable_start()
        self.draw(0)
        self.draw(1)
        self.status.set("请确认图像类型后开始描摹。")

    def verify_source(self):
        if self.source is None or _digest(self.source)!=self.source_digest:
            raise ValueError("原图已变化，请重新导入并确认。")

    def start(self):
        if not self.source or not self.diagram_confirmed.get() or self.timer is not None:
            return
        try:
            self.verify_source()
        except (OSError,ValueError) as exc:
            self.diagram_confirmed.set(False)
            self.enable_start()
            messagebox.showerror("原图已变化",str(exc),parent=self.root)
            return
        engine = self.engine_choice.get()
        codex_consent=False
        if engine==CODEX_ENGINE:
            if not self.codex_options and not self.configure_codex():
                return
            codex_consent=messagebox.askyesno("授权 Codex 本次转换",
                "将使用已登录的 Codex 账户处理当前图片，可能消耗额度。\n"
                "仅限有权限的非敏感示意图；不会启用付费小描或绕过沙箱。\n"
                "是否明确授权发送本图？",parent=self.root)
            if not codex_consent:
                return
        elif engine in ENGINES[1:] and not self.check_cell_paths():
            if not self.configure_cell():
                return
        if self.job:
            try:self.job.close()
            except (OSError,RuntimeError) as exc:
                self.cancel_button.configure(state="normal")
                messagebox.showerror("旧任务清理未完成",str(exc),parent=self.root)
                return
        self.job = None
        self.images[1] = None
        self.draw(1)
        self.save_button.configure(state="disabled")
        self.pptx_button.configure(state="disabled")
        self.editor_button.configure(state="disabled")
        self.objects_button.configure(state="disabled")
        try:
            self.job = TraceJob(self.source, self.quality.get() if engine == "free-svg" else "style",
                                engine=engine, cell_checkout=self.cell_checkout,
                                cell_python=self.cell_python,codex_options=self.codex_options,
                                codex_consent=codex_consent)
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法启动", str(exc), parent=self.root)
            return
        self.open_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.preset.configure(state="disabled")
        self.engine_picker.configure(state="disabled")
        self.engine_config.configure(state="disabled")
        self.confirm.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.region_trace_button.configure(state="disabled")
        self.progress.grid(row=0,column=1,sticky="e",padx=6)
        self.progress.start(15)
        self.status.set(f"正在处理（{engine}），可取消。")
        self.timer = self.root.after(60, self.poll)

    def poll(self):
        self.timer = None
        try:
            report = self.job.poll()
            if report is None:
                self.timer = self.root.after(60, self.poll)
                return
            self.verify_source()
            self.images[1] = self.job.preview()
            self.draw(1)
            self.save_button.configure(state="normal")
            self.pptx_button.configure(state="normal")
            self.editor_button.configure(state="normal")
            self.objects_button.configure(state="normal")
            if report.get("fusion"):
                winner=report["fusion"]["winner"]
                rows=report["fusion"]["candidates"]
                self.status.set(f"Auto Fusion 选择 {winner}（{sum(r['status']=='ok' for r in rows)}/{len(rows)} 候选有效）。请核查科学内容。")
            else:
                self.status.set(f"已生成 {report['audit']['vector_element_count']} 个矢量元素。下一步：独立对象识别或局部精修。旧字可局部换字；全图 OCR 按需开启。")
        except (OSError, ValueError, RuntimeError) as exc:
            # Release failed temporary output before another source is loaded.
            # If cleanup fails, keep the job reference for an explicit retry.
            reason=str(exc)
            if self.job is not None:
                try:
                    self.job.close()
                except (OSError,RuntimeError) as cleanup:
                    reason+="\n临时文件清理失败："+str(cleanup)
                else:self.job=None
            self.images[1]=None
            self.draw(1)
            for button in (self.save_button,self.pptx_button,self.editor_button,self.objects_button):
                button.configure(state="disabled")
            self.set_idle()
            self.status.set("描摹失败，未保存任何文件。")
            messagebox.showerror("描摹失败", reason, parent=self.root)
            return
        self.set_idle()

    def set_idle(self):
        self.progress.stop();self.progress.grid_remove()
        self.open_button.configure(state="normal")
        self.engine_picker.configure(state="readonly")
        self.engine_config.configure(state="normal")
        self.engine_changed()
        self.confirm.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.enable_start()

    def cancel(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.job:
            try:self.job.close()
            except (OSError,RuntimeError) as exc:
                # Keep reference so cleanup can be retried; never start a
                # replacement worker while the old one may still own files.
                self.cancel_button.configure(state="normal")
                self.status.set("取消清理未完成，请再次点击取消。")
                messagebox.showerror("清理未完成",str(exc),parent=self.root)
                return
            self.job = None
        self.set_idle()
        self.status.set("已取消，未保存任何文件。")

    def open_quality(self):
        if not self.job or self.timer is not None or self.images[1] is None:return
        try:
            from .quality_dialog import QualityDialog
            if self.quality_dialog is None or not self.quality_dialog.window.winfo_exists():
                self.quality_dialog=QualityDialog(self.root,*self.images,fusion=self.job.result.get("fusion"),stem=self.source.stem)
            else:self.quality_dialog.window.lift()
        except Exception as exc:messagebox.showerror("质量分析失败",str(exc),parent=self.root)

    def open_ai_drawing(self,*,experimental=False,current=False):
        if self.timer is not None:return
        if experimental:raise ValueError("正式桌面已移除原创绘图实验入口")
        if self.ai_draw_dialog is not None and self.ai_draw_dialog.window.winfo_exists():
            self.ai_draw_dialog.window.lift()
            if current:
                self.status.set("已有识别工作台；请先关闭它，再绑定当前复刻结果。")
                return
            if self.ai_draw_dialog.future is None:self.ai_draw_dialog.set_experimental(experimental)
            return
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
            self.editor_dialog.window.lift();return
        from .ai_draw_dialog import AIDrawDialog
        workspace=None;inputs=None;reference=None
        if current:
            if not self.job or self.images[1] is None:return
            try:
                workspace=TemporaryDirectory(prefix="vs-current-objects-")
                folder=Path(workspace.name)
                ref=folder/"reference.png";svg=folder/"baseline.svg"
                reference=self.images[0].copy();reference.save(ref)
                self.job.export(svg);inputs=(ref,svg)
            except Exception as exc:
                if workspace:workspace.cleanup()
                messagebox.showerror("无法准备当前复刻图",str(exc)[:400],parent=self.root);return
        def open_result(doc):
            if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
                raise ValueError("请先关闭已有编辑器，保留其手工修改")
            from .editor_dialog import EditorDialog
            aligned=reference is not None and reference.size==doc.preview().size
            self.editor_dialog=EditorDialog(self.root,reference if aligned else Image.new("RGBA",doc.preview().size,"white"),None,"AI-Scene",document=doc,blank=not aligned,region_runtime_paths=(self.cell_checkout,self.cell_python))
        try:self.ai_draw_dialog=AIDrawDialog(self.root,open_result,experimental=experimental,bound_inputs=inputs,bound_workspace=workspace)
        except Exception:
            if workspace:workspace.cleanup()
            raise
        self.ai_draw_dialog.configured_codex=self.runtime_values.get("codex","")

    def check_codex(self):
        if self.timer is not None:return
        from .codex_skill import doctor
        filename=self.runtime_values.get("codex") or filedialog.askopenfilename(parent=self.root,title="选择本机 Codex 原生程序（Windows: codex.exe）")
        if not filename:return
        try:
            facts=doctor(filename)
            messagebox.showinfo("Codex 兼容性检查",facts["version"]+"\n所需命令参数已通过检查。\n这不代表账户已登录或实际模型推理已通过。",parent=self.root)
        except Exception as exc:messagebox.showerror("Codex 检查失败",str(exc)[:400],parent=self.root)

    def open_existing_svg(self):
        if self.timer is not None:return
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
            self.editor_dialog.window.lift();return
        filename=filedialog.askopenfilename(parent=self.root,filetypes=[("Editable SVG","*.svg")])
        if not filename:return
        try:
            from .svg_document import SVGDocument
            from .editor_dialog import EditorDialog
            doc=SVGDocument(filename);size=doc.preview().size
            original=None
            if messagebox.askyesno("参考图","是否同时打开原始参考图进行对照？",parent=self.root):
                path=filedialog.askopenfilename(parent=self.root,filetypes=[("Reference","*.png *.jpg *.jpeg *.webp")])
                if not path:return
                original=read_diagram(path)
                if original.size!=size:raise ValueError("参考图与 SVG 渲染尺寸不同，不能直接对照")
            self.editor_dialog=EditorDialog(self.root,original if original is not None else Image.new("RGBA",size,"white"),None,Path(filename).stem,document=doc,blank=original is None)
        except Exception as exc:messagebox.showerror("无法打开 SVG",str(exc)[:400],parent=self.root)

    def export_existing_svg(self):
        if self.timer is not None:return
        if self.pptx_dialog is not None and self.pptx_dialog.window.winfo_exists():
            self.pptx_dialog.window.lift();return
        filename=filedialog.askopenfilename(parent=self.root,filetypes=[("Editable SVG","*.svg")])
        if not filename:return
        try:
            from .svg_document import SVGDocument
            from .pptx_dialog import PPTXDialog
            doc=SVGDocument(filename)
            self.pptx_dialog=PPTXDialog(self.root,doc.export,Path(filename).stem)
        except Exception as exc:messagebox.showerror("无法准备导出",str(exc)[:400],parent=self.root)

    def new_drawing(self):
        if self.timer is not None:return
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
            self.editor_dialog.window.lift();return
        dimensions=simpledialog.askstring("新建科研绘图","画布宽、高（像素）",initialvalue="1200,800",parent=self.root)
        if not dimensions:return
        try:
            from .svg_document import SVGDocument
            from .editor_dialog import EditorDialog
            w,h=map(int,dimensions.split(","))
            doc=SVGDocument.blank(w,h)
            self.editor_dialog=EditorDialog(self.root,Image.new("RGBA",(w,h),"white"),None,"Untitled",document=doc,blank=True)
        except Exception as exc:messagebox.showerror("无法创建画布",str(exc),parent=self.root)

    def open_project(self):
        if self.timer is not None:return
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
            self.editor_dialog.window.lift();return
        filename=filedialog.askopenfilename(parent=self.root,filetypes=[("VectorStudio 项目","*.vsproj")])
        if not filename:return
        try:
            from .project_file import load_project
            from .editor_dialog import EditorDialog
            original,doc=load_project(filename)
            self.editor_dialog=EditorDialog(self.root,original,None,Path(filename).stem,document=doc)
        except Exception as exc:messagebox.showerror("无法打开项目",str(exc),parent=self.root)

    def open_editor(self):
        if not self.job or self.timer is not None or self.images[1] is None:return
        from .editor_dialog import EditorDialog
        try:
            if self.editor_dialog is None or not self.editor_dialog.window.winfo_exists():
                self.editor_dialog=EditorDialog(self.root,self.images[0],self.job.export,self.source.stem,region_runtime_paths=(self.cell_checkout,self.cell_python))
            else:self.editor_dialog.window.lift()
        except Exception as exc:messagebox.showerror("无法打开编辑器",str(exc),parent=self.root)

    def open_pptx(self):
        if not self.job or self.timer is not None or self.images[1] is None:
            return
        from .pptx_dialog import PPTXDialog
        if self.pptx_dialog is None or not self.pptx_dialog.window.winfo_exists():
            try:
                self.pptx_dialog = PPTXDialog(self.root, self.job.export, self.source.stem)
            except (OSError, ValueError, RuntimeError) as exc:
                messagebox.showerror("无法准备导出", str(exc), parent=self.root)
        else:
            self.pptx_dialog.window.lift()

    def choose_destination(self):
        if not self.job or self.images[1] is None:
            return
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".svg",
                                           filetypes=[("可编辑 SVG", "*.svg")], confirmoverwrite=False,
                                           initialfile=self.source.stem + ".svg")
        if not path:
            return
        replace = Path(path).exists()
        if replace and not messagebox.askyesno("文件已存在", "覆盖这个 SVG 文件？", parent=self.root):
            return
        try:
            destination = self.job.export(Path(path), overwrite=replace)
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("保存失败", str(exc), parent=self.root)
        else:
            self.status.set(f"已保存：{destination.name}")

    def close(self):
        if self.region_trace_dialog is not None and self.region_trace_dialog.window.winfo_exists() and not self.region_trace_dialog.close():return
        if self.ai_draw_dialog is not None and self.ai_draw_dialog.window.winfo_exists() and not self.ai_draw_dialog.close():return
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists() and not self.editor_dialog.close():return
        if self.region_ocr_dialog is not None and self.region_ocr_dialog.window.winfo_exists():
            self.region_ocr_dialog.close()
        if self.pptx_dialog is not None and self.pptx_dialog.window.winfo_exists():
            if not self.pptx_dialog.close():
                return
        if self.ocr_dialog is not None and self.ocr_dialog.window.winfo_exists():
            if not self.ocr_dialog.close():
                return
        if self.batch_dialog is not None and self.batch_dialog.window.winfo_exists():
            self.batch_dialog.close()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.job:
            try:self.job.close()
            except (OSError,RuntimeError) as exc:
                self.cancel_button.configure(state="normal")
                messagebox.showerror("关闭前清理未完成",str(exc),parent=self.root)
                return
        for redraw in self.redraws:redraw.cancel()
        self.root.destroy()
        for surface in self.surfaces:surface.clear()
        self.photos[:]=[None,None]
        self.images[:]=[None,None]
        self.job=None
        self.quality=self.diagram_confirmed=self.status=self.source_label=self.engine_choice=None


def main():
    from .dpi import enable
    enable()
    root = tk.Tk()
    Desktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
