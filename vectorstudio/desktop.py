"""Local desktop shell for comparing a diagram and its actual SVG render."""

import os
from pathlib import Path
import shutil
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, simpledialog

from PIL import Image, ImageTk

from .batch_dialog import BatchDialog
from .desktop_job import TraceJob
from .engine import PRESETS, read_diagram
from .labels import _digest
from .cell_engine import ENGINES
from .codex_skill import ENGINE as CODEX_ENGINE
from .fusion import ENGINE as FUSION_ENGINE


def discover_codex_options():
    """Reuse explicitly configured local runtimes and a native Codex CLI."""
    runtime_root = discover_runtime_root()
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


def discover_runtime_root():
    """Find the sibling optional runtimes beside a packaged or source app."""
    configured = os.environ.get("VECTORSTUDIO_RUNTIME_ROOT")
    candidates = [Path(configured).expanduser()] if configured else []
    if getattr(sys, "frozen", False):
        candidates.extend(parent / "VectorStudio-Runtimes" for parent in Path(sys.executable).resolve().parents)
    else:
        candidates.extend(parent / "VectorStudio-Runtimes" for parent in Path(__file__).resolve().parents)
    for candidate in candidates:
        if (candidate / "Free-Svg" / "scripts" / "local_runtime.py").is_file():
            return candidate
    return None


class Desktop:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.source = None
        self.source_digest = None
        self.region_ocr_dialog = None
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
        self.quality = tk.StringVar(root, value="style")
        self.codex_options = discover_codex_options()
        self.engine_choice = tk.StringVar(root, value=CODEX_ENGINE if self.codex_options else "free-svg")
        runtime_root = discover_runtime_root()
        self.cell_checkout = os.environ.get("VECTORSTUDIO_CELL_CHECKOUT") or (str(runtime_root / "cell-su7free") if runtime_root else None)
        cell_python = runtime_root / "cell-python" / ("Scripts/python.exe" if os.name == "nt" else "bin/python") if runtime_root else None
        self.cell_python = os.environ.get("VECTORSTUDIO_CELL_PYTHON") or (str(cell_python) if cell_python and cell_python.is_file() else None)
        self.diagram_confirmed = tk.BooleanVar(root)
        self.status = tk.StringVar(root, value="选择 PNG 或 JPG 图示开始。默认离线；AI 仅在明确授权时发送。")
        self.source_label = tk.StringVar(root, value="尚未导入")
        root.title("VectorStudio Pro | 科研图形重建")
        root.geometry("1080x680")
        root.minsize(800, 480)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)
        root.protocol("WM_DELETE_WINDOW", self.close)

        toolbar = ttk.Frame(root, padding=(16, 14, 16, 6))
        toolbar.grid(row=0, column=0, sticky="ew")
        self.open_button = ttk.Button(toolbar, text="导入 PNG/JPG", command=self.choose_source)
        self.open_button.pack(side="left")
        self.batch_button = ttk.Button(toolbar, text="批量转换（Free-Svg）", command=self.open_batch)
        # Keep batch conversion in the secondary tools menu; existing job state handling remains.
        self.batch_button.pack_forget()
        ttk.Label(toolbar, text="  描摹预设：").pack(side="left")
        self.preset = ttk.Combobox(toolbar, textvariable=self.quality, values=PRESETS,
                                   state="readonly", width=10)
        self.preset.pack(side="left", padx=(0, 10))
        self.start_button = ttk.Button(toolbar, text="开始描摹", command=self.start, state="disabled")
        self.start_button.pack(side="left", padx=2)
        self.cancel_button = ttk.Button(toolbar, text="取消", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="left", padx=2)
        self.save_button = ttk.Button(toolbar, text="保存 SVG", command=self.choose_destination,
                                      state="disabled")
        self.save_button.pack(side="left", padx=2)
        actions=ttk.Frame(root,padding=(16,0,16,4))
        actions.grid(row=3,column=0,sticky="ew")
        self.editor_button = ttk.Button(actions,text="编辑当前复刻图…",command=self.open_editor,state="disabled")
        self.editor_button.pack(side="left",padx=2)
        self.project_button = ttk.Button(actions,text="打开项目…",command=self.open_project)
        self.project_button.pack(side="left",padx=2)
        self.new_button=ttk.Button(actions,text="新建绘图…",command=self.new_drawing)
        self.new_button.pack_forget()
        self.ai_button=ttk.Button(actions,text="AI 语义重建…",command=self.open_ai_drawing)
        self.ai_button.pack(side="left",padx=2)
        self.quality_button=ttk.Button(actions,text="质量分析…",command=self.open_quality,state="disabled")
        self.quality_button.pack(side="left",padx=2)
        ttk.Button(actions,text="打开已有 SVG…",command=self.open_existing_svg).pack(side="left",padx=2)
        ttk.Button(actions,text="导出已有 SVG…",command=self.export_existing_svg).pack(side="left",padx=2)
        tools=ttk.Menubutton(toolbar,text="更多工具")
        menu=tk.Menu(tools,tearoff=False)
        menu.add_command(label="批量转换（Free-Svg）",command=self.open_batch)
        menu.add_command(label="新建空白矢量画布",command=self.new_drawing)
        menu.add_command(label="Codex 本地环境检查",command=self.check_codex)
        menu.add_separator()
        menu.add_command(label="高级实验功能（原创绘图）",command=lambda:self.open_ai_drawing(experimental=True))
        tools.configure(menu=menu);tools.pack(side="left",padx=6)
        self.confirm = ttk.Checkbutton(root, text="我确认这是示意图或流程图，不是原始实验或临床影像",
                                       variable=self.diagram_confirmed, command=self.enable_start)
        self.confirm.grid(row=1, column=0, sticky="w", padx=16, pady=(2, 4))
        details = ttk.Frame(root, padding=(16, 2))
        details.grid(row=2, column=0, sticky="ew")
        ttk.Label(details, textvariable=self.source_label).pack(side="left")
        self.ocr_button = ttk.Button(details, text="OCR文字工作台（PNG）",
                                     command=self.open_ocr, state="disabled")
        self.ocr_button.pack(side="right")
        self.region_ocr_button = ttk.Button(details, text="框选 OCR（文字层）",
                                            command=self.open_region_ocr, state="disabled")
        self.region_ocr_button.pack(side="right", padx=4)
        self.pptx_button = ttk.Button(details, text="专业导出…", command=self.open_pptx, state="disabled")
        self.pptx_button.pack(side="right", padx=6)
        self.engine_picker = ttk.Combobox(details, textvariable=self.engine_choice,
                                          values=(*ENGINES,FUSION_ENGINE,CODEX_ENGINE), state="readonly", width=21)
        self.engine_picker.pack(side="left", padx=5)
        self.engine_picker.bind("<<ComboboxSelected>>", self.engine_changed)
        self.engine_config = ttk.Button(details, text="引擎设置", command=self.configure_engine)
        self.engine_config.pack(side="left", padx=3)

        body = ttk.Frame(root, padding=(16, 6))
        body.grid(row=4, column=0, sticky="nsew")
        body.rowconfigure(0, weight=1)
        self.canvases = []
        for i, title in enumerate(("导入原图", "SVG 渲染预览")):
            body.columnconfigure(i, weight=1, uniform="preview")
            pane = ttk.LabelFrame(body, text=title, padding=6)
            pane.grid(row=0, column=i, sticky="nsew", padx=(0, 6) if i == 0 else (6, 0))
            canvas = tk.Canvas(pane, background="#eef0f3", width=300, height=250, highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            canvas.bind("<Configure>", lambda _event, slot=i: self.draw(slot))
            self.canvases.append(canvas)
        ttk.Label(root, textvariable=self.status, padding=(16, 8)).grid(row=5, column=0, sticky="w")

    def enable_start(self):
        if self.source and self.diagram_confirmed.get() and self.timer is None:
            self.start_button.configure(state="normal")
        else:
            self.start_button.configure(state="disabled")

        eligible = (self.source and self.source.suffix.lower() == ".png"
                    and self.diagram_confirmed.get() and self.timer is None)
        self.ocr_button.configure(state="normal" if eligible else "disabled")
        region_eligible = self.source and self.diagram_confirmed.get() and self.timer is None
        self.region_ocr_button.configure(state="normal" if region_eligible else "disabled")

    def engine_changed(self, _event=None):
        if self.engine_choice.get() != "free-svg":
            self.quality.set("style")
            self.preset.configure(state="disabled")
        else:
            self.preset.configure(state="readonly")
        self.enable_start()

    def configure_engine(self):
        if self.engine_choice.get()==CODEX_ENGINE:
            return self.configure_codex()
        return self.configure_cell()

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
        self.status.set("Codex 已选择；实际启动时核验 CLI、固定版本和运行环境。")
        return True

    def configure_cell(self):
        checkout = filedialog.askdirectory(parent=self.root, title="选择固定版本的 cell-su7free 仓库")
        if not checkout:
            return False
        python = filedialog.askopenfilename(parent=self.root, title="选择独立环境的 Python 可执行文件")
        if not python:
            return False
        self.cell_checkout, self.cell_python = checkout, python
        self.status.set("已选择独立引擎环境，启动转换时核验版本。")
        return True

    def open_ocr(self):
        if (not self.source or self.source.suffix.lower() != ".png"
                or not self.diagram_confirmed.get() or self.timer is not None):
            return
        from .ocr_dialog import OCRDialog
        engine = self.engine_choice.get()
        # Codex traces vectors; OCR text stays local and is added as native SVG text.
        if engine == CODEX_ENGINE:
            engine = "cell-precision"
        if engine in ENGINES[1:] and not (self.cell_checkout and self.cell_python):
            if not self.configure_cell():
                return
        free_checkout = free_home = None
        if self.codex_options:
            _binary, free_checkout, free_home, _python = self.codex_options
        if self.ocr_dialog is None or not self.ocr_dialog.window.winfo_exists():
            self.ocr_dialog = OCRDialog(self.root, self.source, self.images[0], self.quality.get(),
                                        engine=engine,cell_checkout=self.cell_checkout,
                                        cell_python=self.cell_python,free_checkout=free_checkout,
                                        free_home=free_home)
        self.ocr_dialog.window.lift()
        self.ocr_dialog.window.grab_set()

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
        canvas = self.canvases[slot]
        canvas.delete("all")
        if self.images[slot] is None:
            self.photos[slot] = None
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        image = self.images[slot].copy()
        image.thumbnail((max(1, width - 20), max(1, height - 20)), Image.Resampling.LANCZOS)
        card = Image.new("RGBA", image.size, "white")
        card.alpha_composite(image)
        photo = ImageTk.PhotoImage(card, master=self.root)
        self.photos[slot] = photo
        canvas.create_image(width // 2, height // 2, image=photo)

    def open_batch(self):
        if self.timer is not None:return
        if self.batch_dialog is None or not self.batch_dialog.window.winfo_exists():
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
        self.quality_button.configure(state="disabled")
        self.enable_start()
        self.draw(0)
        self.draw(1)
        self.status.set("请确认图像类型后开始描摹。")

    def start(self):
        if not self.source or not self.diagram_confirmed.get() or self.timer is not None:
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
        elif engine in ENGINES[1:] and not (self.cell_checkout and self.cell_python):
            if not self.configure_cell():
                return
        if self.job:
            self.job.close()
        self.job = None
        self.images[1] = None
        self.draw(1)
        self.save_button.configure(state="disabled")
        self.pptx_button.configure(state="disabled")
        self.editor_button.configure(state="disabled")
        self.quality_button.configure(state="disabled")
        try:
            self.job = TraceJob(self.source, self.quality.get() if engine == "free-svg" else "style",
                                engine=engine, cell_checkout=self.cell_checkout,
                                cell_python=self.cell_python,codex_options=self.codex_options,
                                codex_consent=codex_consent)
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法启动", str(exc), parent=self.root)
            return
        self.open_button.configure(state="disabled")
        self.batch_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.preset.configure(state="disabled")
        self.engine_picker.configure(state="disabled")
        self.engine_config.configure(state="disabled")
        self.confirm.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.ocr_button.configure(state="disabled")
        self.region_ocr_button.configure(state="disabled")
        self.status.set(f"正在处理（{engine}），可取消。")
        self.timer = self.root.after(60, self.poll)

    def poll(self):
        self.timer = None
        try:
            report = self.job.poll()
            if report is None:
                self.timer = self.root.after(60, self.poll)
                return
            self.images[1] = self.job.preview()
            self.draw(1)
            self.save_button.configure(state="normal")
            self.pptx_button.configure(state="normal")
            self.editor_button.configure(state="normal")
            self.quality_button.configure(state="normal")
            if report.get("fusion"):
                winner=report["fusion"]["winner"]
                rows=report["fusion"]["candidates"]
                self.status.set(f"Auto Fusion 选择 {winner}（{sum(r['status']=='ok' for r in rows)}/{len(rows)} 候选有效）。请核查科学内容。")
            else:
                self.status.set(f"已生成 {report['audit']['vector_element_count']} 个矢量对象，可保存 SVG。")
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.set("描摹失败，未保存任何文件。")
            messagebox.showerror("描摹失败", str(exc), parent=self.root)
        self.set_idle()

    def set_idle(self):
        self.open_button.configure(state="normal")
        self.batch_button.configure(state="normal")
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
            self.job.close()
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

    def open_ai_drawing(self,*,experimental=False):
        if self.timer is not None:return
        if self.ai_draw_dialog is not None and self.ai_draw_dialog.window.winfo_exists():
            self.ai_draw_dialog.window.lift()
            if self.ai_draw_dialog.future is None:self.ai_draw_dialog.set_experimental(experimental)
            return
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
            self.editor_dialog.window.lift();return
        from .ai_draw_dialog import AIDrawDialog
        def open_result(doc):
            if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists():
                raise ValueError("请先关闭已有编辑器，保留其手工修改")
            from .editor_dialog import EditorDialog
            self.editor_dialog=EditorDialog(self.root,Image.new("RGBA",doc.preview().size,"white"),None,"AI-Scene",document=doc,blank=True)
        self.ai_draw_dialog=AIDrawDialog(self.root,open_result,experimental=experimental)

    def check_codex(self):
        if self.timer is not None:return
        from .codex_skill import doctor
        filename=filedialog.askopenfilename(parent=self.root,title="选择本机 Codex 原生程序（Windows: codex.exe）")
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
                self.editor_dialog=EditorDialog(self.root,self.images[0],self.job.export,self.source.stem)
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
            self.job.close()
        self.root.destroy()
        self.photos[:]=[None,None]
        self.quality=self.diagram_confirmed=self.status=self.source_label=self.engine_choice=None


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
