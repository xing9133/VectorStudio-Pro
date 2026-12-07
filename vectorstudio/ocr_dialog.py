"""Tk review for an optional, separately provisioned offline OCR runtime."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import io
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox, ttk

from PIL import Image, ImageTk

from . import ocr
from .text_table import ocr_values,confidence


class OCRDialog:
    def __init__(self, parent, source, original, quality, *, engine="free-svg",
                 cell_checkout=None, cell_python=None, free_checkout=None, free_home=None, copy_source=False, base_svg=None):
        self.window = tk.Toplevel(parent)
        self.window.title("VectorStudio Pro · 文字校对工作台")
        self.window.geometry("1240x790")
        self.window.minsize(1024,640)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.source, self.original, self.quality = source, original, quality
        self.engine, self.cell_checkout, self.cell_python = engine, cell_checkout, cell_python
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.work = TemporaryDirectory(prefix="vectorstudio-ocr-review-")
        self.folder = Path(self.work.name)
        if copy_source or Path(source).suffix.lower()!=".png":
            # Preserve original image data; OCR expects a normalized PNG.
            self.source=self.folder/"reference.png"
            self.original.convert("RGBA").save(self.source)
        self.trace_base = None
        if base_svg is not None:
            self.trace_base=self.folder/"existing-trace.svg"
            self.trace_base.write_bytes(base_svg)
        self.future = None
        self.pptx_dialog = None
        self.editor_dialog = None
        self.review = None
        self.drafts = {}
        self.selected_key = None
        self.result = None
        self.preview_image = None
        self.preview_stats = None
        self.resolved_text = {}
        self.source_hit_mapping = None
        self.manual_box_mode=False
        self.manual_start=None
        self.manual_mapping=None
        self.quality_dialog = None
        self.photo = None
        root = self.window
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)
        self.status = tk.StringVar(root, "先识别、核对，再预览原生文字。回填生成新的 SVG，不修改原图。")
        from .ai_profiles import load_profiles,Profile,MODES
        try:
            self.ai_profiles=load_profiles()
        except (OSError,ValueError) as exc:
            self.ai_profiles={m:Profile() for m in MODES}
            self.status.set("AI配置文件无效，已使用默认设置；未覆盖原配置。")
        self.checkout = tk.StringVar(root, str(free_checkout or os.environ.get("VECTORSTUDIO_FREE_CHECKOUT", "")))
        self.home = tk.StringVar(root, str(free_home or os.environ.get("FREE_SVG_HOME", "")))
        header=ttk.Frame(root,padding=(14,10,14,4));header.grid(row=0,column=0,sticky="ew")
        ttk.Label(header,text="文字校对工作台",style="Title.TLabel").pack(side="left")
        ttk.Label(header,text="识别 → 核对 → 回填",style="Muted.TLabel").pack(side="left",padx=10)
        options=ttk.Frame(root,padding=(14,4));options.grid(row=1,column=0,sticky="ew")
        options.grid_remove()
        self.options_toggle=ttk.Button(header,text="运行环境 / AI 设置",command=lambda:options.grid_remove() if options.winfo_ismapped() else options.grid())
        self.options_toggle.pack(side="right")
        options.columnconfigure(1, weight=1)
        self.options = []
        for i, (title, var) in enumerate((("Free-Svg 源码目录",self.checkout),("已安装运行目录",self.home))):
            ttk.Label(options,text=title).grid(row=i,column=0,sticky="w")
            entry = ttk.Entry(options,textvariable=var)
            entry.grid(row=i,column=1,sticky="ew",padx=5,pady=2)
            browse = ttk.Button(options,text="浏览…",command=lambda v=var:self.browse(v))
            browse.grid(row=i,column=2)
            self.options.extend((entry,browse))
        actions = ttk.Frame(root, padding=(12, 0))
        actions.grid(row=2,column=0,sticky="ew")
        self.settings_button = ttk.Button(options,text="AI 模型设置…",command=self.configure_ai)
        self.settings_button.grid(row=2,column=1,sticky="w",pady=3)
        self.probe_button = ttk.Button(options,text="模型能力检测…",command=self.probe_ai)
        self.probe_button.grid(row=2,column=2,sticky="e",pady=3)
        self.detect_button = ttk.Button(actions,text="1. 离线识别",command=self.detect)
        self.tiled_button = ttk.Button(actions,text="分区识别（高清）",command=lambda:self.detect(tiled=True))
        self.ai_button = ttk.Button(actions,text="AI 识别…",command=self.detect_ai)
        self.browser_button = ttk.Button(actions,text="ChatGPT网页辅助…",command=self.browser_assist)
        self.siwc_session=None
        self.siwc_button=ttk.Button(actions,text="ChatGPT订阅识别（实验）…",command=self.siwc_assist)
        self.preview_button = ttk.Button(actions,text="2. 高保真文字回填",command=lambda:self.preview(fit_typography=True,protect_outside=True))
        self.local_restore_button=ttk.Button(actions,text="保留底稿回填",command=self.preview_existing)
        self.ai_edit_button = ttk.Button(actions,text="AI 去字预览…",command=self.preview_ai_edit)
        self.professional_button = ttk.Button(actions,text="小描专业重建…",command=self.preview_professional)
        self.save_button = ttk.Button(actions,text="3. 保存 SVG",command=self.save)
        self.editor_button = ttk.Button(actions,text="矢量编辑…",command=self.open_editor)
        self.pptx_button = ttk.Button(actions,text="专业导出…",command=self.open_pptx)
        self.manual_button = ttk.Button(actions,text="框选录入文字",command=self.begin_manual_box)
        self.quality_button = ttk.Button(actions,text="质量分析…",command=self.open_quality)
        self.fit_button = ttk.Button(actions,text="普通字体拟合预览",command=lambda:self.preview(fit_typography=True))
        self.flat_button = ttk.Button(actions,text="纯色背景修复预览",command=lambda:self.preview(fit_typography=True,flat_repair=True))
        self.protected_button = ttk.Button(actions,text="保护框外·文字回填",command=lambda:self.preview(fit_typography=True,protect_outside=True))
        for i,w in enumerate((self.detect_button,self.manual_button,self.preview_button,self.save_button,self.editor_button,self.pptx_button)):
            w.grid(row=0,column=i,sticky="ew",padx=3,pady=3)
            actions.columnconfigure(i,weight=1)
        for w in (self.detect_button,self.preview_button,self.save_button):w.configure(style="Primary.TButton")
        advanced=(self.tiled_button,self.ai_button,self.ai_edit_button,self.professional_button,self.quality_button,self.fit_button,self.flat_button,self.protected_button,self.browser_button,self.siwc_button)
        for i,w in enumerate(advanced):
            w.grid(row=2+i//5,column=i%5,sticky="ew",padx=3,pady=3);w.grid_remove()
        self.advanced_visible=False
        def toggle_advanced():
            self.advanced_visible=not self.advanced_visible
            for button in advanced:
                if self.advanced_visible:button.grid()
                else:button.grid_remove()
            advanced_toggle.configure(text="收起高级识别与修复" if self.advanced_visible else "高级识别与修复…")
        advanced_toggle=ttk.Button(actions,text="高级识别与修复…",command=toggle_advanced)
        advanced_toggle.grid(row=1,column=0,columnspan=2,sticky="w",padx=3,pady=3)
        if self.trace_base is not None:
            self.local_restore_button.grid(row=1,column=2,columnspan=2,sticky="w",padx=3,pady=3)

        body = ttk.Panedwindow(root,orient="horizontal")
        body.grid(row=3,column=0,sticky="nsew",padx=12,pady=5)
        left, right = ttk.Frame(body), ttk.Frame(body)
        body.add(left,weight=3)
        body.add(right,weight=3)
        self.view = tk.StringVar(root,"source")
        modes=ttk.Frame(left);modes.pack(fill="x")
        for i,(text,value) in enumerate((("原图全览","source"),("回填全览","preview"),("原图文字放大","detail-source"),("回填文字放大","detail-preview"))):
            ttk.Radiobutton(modes,text=text,variable=self.view,value=value,
                            command=self.draw).grid(row=i//2,column=i%2,sticky="w")
        self.canvas = tk.Canvas(left,background="#e8eef5",highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda _event:self.draw())
        self.canvas.bind("<ButtonPress-1>",self.source_press)
        self.canvas.bind("<B1-Motion>",self.source_drag)
        self.canvas.bind("<ButtonRelease-1>",self.source_release)
        self.canvas.bind("<Escape>",lambda _:self.cancel_manual_box())
        ttk.Label(right,text="选中一行，核对文字。未确认的标签不回填。",wraplength=320).pack(anchor="w")
        listing=ttk.Frame(right)
        listing.pack(fill="both",expand=True)
        self.tree = ttk.Treeview(listing,columns=("label","accept","font","size","color","confidence"),show="headings",height=7)
        for k,label,width in (("label","识别 / 校对文字",160),("accept","回填",45),("font","字体",80),("size","字号",55),("color","颜色",75),("confidence","置信度",70)):
            self.tree.heading(k,text=label);self.tree.column(k,width=width,minwidth=40,stretch=False)
        scroll=ttk.Scrollbar(listing,command=self.tree.yview)
        horizontal=ttk.Scrollbar(listing,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set,xscrollcommand=horizontal.set)
        scroll.pack(side="right",fill="y");horizontal.pack(side="bottom",fill="x")
        self.tree.pack(side="left",fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.selection)
        self.edit = tk.StringVar(root)
        self.approved = tk.BooleanVar(root)
        self.entry = ttk.Entry(right,textvariable=self.edit)
        self.entry.pack(fill="x",pady=3)
        def show_symbols():
            from .scientific_text import palette
            if hasattr(self,"symbol_panel"):
                if self.symbol_panel.winfo_ismapped():self.symbol_panel.pack_forget()
                else:self.symbol_panel.pack(after=symbol_button,anchor="w")
            else:
                self.symbol_panel=palette(right,self.entry)
                self.symbol_panel.pack(after=symbol_button,anchor="w")
        symbol_button=ttk.Button(right,text="科研符号 α β γ κ ₂ ²⁺…",command=show_symbols)
        symbol_button.pack(anchor="w")
        self.alternative_text=tk.StringVar(root,"")
        ttk.Label(right,textvariable=self.alternative_text,wraplength=320).pack(anchor="w")
        self.tick = ttk.Checkbutton(right,text="此条已核对，允许回填",variable=self.approved)
        self.tick.pack(anchor="w")
        self.update_button = ttk.Button(right,text="应用此条修改",command=self.update_row)
        self.update_button.pack(anchor="w",pady=3)
        self.next_button=ttk.Button(right,text="应用此条并切换下一条",command=self.update_next)
        self.next_button.pack(anchor="w",pady=2)
        formats=ttk.Frame(right);formats.pack(fill="x",pady=3)
        self.format_button=ttk.Button(formats,text="此条格式…",command=lambda:self.change_format(False))
        self.format_button.pack(side="left")
        self.bulk_format_button=ttk.Button(formats,text="已批准文字统一格式…",command=lambda:self.change_format(True))
        self.bulk_format_button.pack(side="left",padx=4)
        self.low_button=ttk.Button(formats,text="下一低置信度",command=self.next_low)
        self.low_button.pack(side="left")
        self.color_swatch=tk.Label(right,text="颜色：自动",anchor="w");self.color_swatch.pack(fill="x")
        ttk.Label(right,text="未指定字体及颜色为自动；约字号来自文字框高度，非原字体测量。",wraplength=360).pack(anchor="w")
        self.tree.bind("<Double-1>",lambda _event:self.entry.focus_set())
        self.entry.bind("<Return>",lambda _event:self.update_row())
        ttk.Label(root,textvariable=self.status,wraplength=900,padding=(12,6)).grid(row=4,column=0,sticky="w")
        self.refresh()

    def browse(self, var):
        path=filedialog.askdirectory(parent=self.window)
        if path:
            var.set(path)

    def refresh(self):
        busy = self.future is not None
        ready = self.review is not None and any(r["approved"] for r in self.review["text_elements"])
        selected = self.review is not None and bool(self.tree.selection())
        for w in (self.detect_button,self.tiled_button,self.ai_button,self.browser_button,self.siwc_button,self.settings_button,self.probe_button,*self.options):
            w.configure(state="disabled" if busy else "normal")
        self.manual_button.configure(state="normal" if not busy else "disabled")
        if busy:self.cancel_manual_box(announce=False)
        self.preview_button.configure(state="normal" if ready and not busy else "disabled")
        self.local_restore_button.configure(state="normal" if ready and not busy and self.trace_base is not None else "disabled")
        self.fit_button.configure(state="normal" if ready and not busy else "disabled")
        self.flat_button.configure(state="normal" if ready and not busy else "disabled")
        self.protected_button.configure(state="normal" if ready and not busy else "disabled")
        self.ai_edit_button.configure(state="normal" if ready and not busy else "disabled")
        self.professional_button.configure(state="normal" if ready and not busy else "disabled")
        self.save_button.configure(state="normal" if self.result and not busy else "disabled")
        self.pptx_button.configure(state="normal" if self.result and not busy else "disabled")
        self.editor_button.configure(state="normal" if self.result and not busy else "disabled")
        self.quality_button.configure(state="normal" if self.result and not busy else "disabled")
        self.bulk_format_button.configure(state="normal" if ready and not busy else "disabled")
        self.low_button.configure(state="normal" if self.review is not None and not busy else "disabled")
        for w in (self.entry,self.tick,self.update_button,self.next_button,self.format_button):
            w.configure(state="normal" if selected and not busy else "disabled")

    def runtime_options(self):
        if not self.checkout.get().strip() or not self.home.get().strip():
            raise ValueError("请选择 Free-Svg 源码目录和已安装的运行目录。")
        checkout,home=map(lambda s:Path(s.strip()).expanduser(),(self.checkout.get(),self.home.get()))
        relative = Path("Scripts/python.exe") if os.name=="nt" else Path("bin/python")
        python=home/"venvs"/"free-svg"/relative
        return checkout,home,python

    def work_on(self, function, ready):
        self.future=self.pool.submit(function)
        self.refresh()
        self.window.after(40, lambda:self.poll(ready))

    def poll(self, ready):
        if not self.future.done():
            self.window.after(40,lambda:self.poll(ready))
            return
        f,self.future=self.future,None
        try:
            ready(f.result())
        except Exception as exc:
            self.status.set(f"操作未完成，未保存：{exc}")
        finally:
            self.refresh()

    def invalidate(self):
        self.result = self.preview_image = None
        self.preview_stats=None
        self.resolved_text={}
        if self.review is not None:
            for key in self.tree.get_children():
                self.tree.item(key,values=self.display_values(self.review["text_elements"][int(key)]))
        self.view.set("detail-source" if self.view.get().startswith("detail") else "source")
        self.update_swatch(self.current()[1])
        self.draw()

    def detect(self,*,tiled=False):
        if self.future is not None:
            return
        try:
            options=self.runtime_options()
        except ValueError as exc:
            self.status.set(str(exc))
            return
        self.review=None
        self.drafts.clear()
        self.selected_key=None
        self.tree.delete(*self.tree.get_children())
        self.invalidate()
        folder,source=self.folder,self.source
        def run():
            with TemporaryDirectory(dir=folder) as temp:
                path=Path(temp)/"review.json"
                runtime=ocr.LocalRuntime(*options)
                if tiled:
                    from .tiled_ocr import detect_tiled
                    detect_tiled(source,path,runtime)
                else:ocr.detect(source,path,runtime)
                return ocr._json(path)
        self.status.set("正在分区离线识别，所有候选仍需核对。" if tiled else "正在离线识别。识别期间可查看原图，不会保存任何输出。")
        self.work_on(run,self.show_review)

    def choose_ai_mode(self):
        choice=simpledialog.askstring("模型类型","输入 vision（视觉识别）或 edit（图像编辑）：",
                                      initialvalue="vision",parent=self.window)
        if choice is None:
            return None
        choice=choice.strip().lower()
        if choice not in ("vision","edit"):
            self.status.set("请选择 vision 或 edit。")
            return None
        return choice

    def configure_ai(self,mode=None):
        from .ai_profiles import Profile,save_profiles,provider_presets
        mode=mode or self.choose_ai_mode()
        if not mode:
            return None
        old=self.ai_profiles[mode]
        presets=provider_presets(mode)
        choices=list(presets)
        choice=simpledialog.askinteger("AI 服务选择","0. 保留当前地址及模型\n"+"\n".join(f"{i+1}. {name}" for i,name in enumerate(choices)),
                                       initialvalue=0,minvalue=0,maxvalue=len(choices),parent=self.window)
        if choice is None:return None
        if choice:old=presets[choices[choice-1]]
        base=simpledialog.askstring("AI 接口","可信服务商 API Base URL（不含密钥）：",
                                    initialvalue=old.base_url,parent=self.window)
        if not base:
            return None
        model=simpledialog.askstring("模型 ID","输入此接口实际支持的模型 ID：",
                                     initialvalue=old.model,parent=self.window)
        if not model:
            return None
        profile=Profile(base.strip(),model.strip())
        try:
            config=profile.validate(mode)
            proposed=dict(self.ai_profiles,**{mode:profile})
            save_profiles(proposed)
        except (OSError,ValueError) as exc:
            self.status.set("配置保存失败："+str(exc))
            return None
        self.ai_profiles=proposed
        self.status.set("模型地址及ID已保存；未保存密钥，也未调用模型。")
        return config

    def ai_config(self,mode):
        profile=self.ai_profiles[mode]
        if not profile.model:
            return self.configure_ai(mode)
        try:
            return profile.validate(mode)
        except ValueError as exc:
            self.status.set(str(exc))
            return None

    def request_key(self,config):
        # Never silently reuse a generic key at a user-configured third-party origin.
        return simpledialog.askstring("API 密钥",
            "请输入 "+config.base_url+" 的专用密钥（仅本次请求，不保存）：",
            show="*",parent=self.window)

    def probe_ai(self):
        if self.future is not None:
            return
        from .ai_profiles import probe
        mode=self.choose_ai_mode()
        if not mode:
            return
        config=self.ai_config(mode)
        if not config:
            return
        if not messagebox.askyesno("授权模型能力检测",
            "只发送程序生成的测试图到 "+config.base_url+"，不发送当前科研图片。\n"
            "测试可能计费，是否授权？",parent=self.window):
            return
        key=self.request_key(config)
        if not key:
            return
        profile=self.ai_profiles[mode]
        def ready(report):
            detail=("测试文字匹配："+str(report["expected_label_found"])
                    if mode=="vision" else "尺寸匹配："+str(report["same_canvas"]))
            self.status.set("接口响应格式有效；"+detail+"。不代表科研图复刻精度通过。")
        self.status.set("正在验证指定模型；只发送合成测试图。")
        self.work_on(lambda:probe(profile,mode,key,consent=True),ready)

    def accept_ai_candidates(self,document,provider):
        from .review_merge import merge_reviews
        self.capture_draft()
        if self.drafts:
            raise ValueError("请先应用当前校对修改；未覆盖旧清单。")
        result,stats=merge_reviews(self.review,document,ocr._identity(self.source),provider)
        self.review=None;self.drafts.clear();self.selected_key=None
        self.tree.delete(*self.tree.get_children());self.invalidate()
        self.show_review(result);self.refresh()
        self.status.set(f"合并 {provider}：匹配 {stats['matched']}，新备选 {stats['alternatives']}，补录 {stats['added']}，"
                        f"跳过歧义 {stats['ambiguous']}，保留已批准 {stats['approved_preserved']}。新增均需审核。")

    def ai_review_ready(self):
        self.capture_draft()
        if self.drafts:
            self.status.set("请先应用尚未保存的文字校对，再进行 AI 识别。")
            return False
        return True

    def siwc_assist(self):
        if self.future is not None or not self.ai_review_ready():return
        from . import siwc
        if not messagebox.askyesno("Continue with ChatGPT（实验）",
                "此为官方账户授权实验入口，仅个人本机使用。登录使用订阅额度，不读取网页 Cookie，不回退到付费 API。"
                "登录后单独确认图片发送。Windows 可选择使用本机用户加密保存登录。继续？",parent=self.window):return
        remember=os.name=="nt" and messagebox.askyesno("记住登录","将可续期凭据通过 Windows DPAPI 加密保存到当前用户配置目录？选否仅保留本次会话。",parent=self.window)
        def connect():
            session=self.siwc_session
            try:
                if session is not None:session.bearer()
            except ValueError:session=None
            if session is None and remember:session=siwc.resume(consent=True)
            if session is None:session=siwc.sign_in(consent=True,remember=remember)
            return session,siwc.list_models(session)
        def connected(result):
            self.siwc_session,models=result
            if not models:self.status.set("当前账号没有可用模型。");return
            shown=models[:30]
            i=simpledialog.askinteger("选择当前账户模型","\\n".join(f"{i+1}. {name} ({slug})" for i,(slug,name) in enumerate(shown)),
                                      initialvalue=1,minvalue=1,maxvalue=len(shown),parent=self.window)
            if i is None:return
            model=shown[i-1][0]
            if not messagebox.askyesno("授权本图识别","向 OpenAI 正式 Responses API 发送当前图像，使用 ChatGPT 计划额度。"
               "仅限有权限的非敏感示意图。识别成功后合并到当前校对清单，不自动批准新增候选。是否授权？",parent=self.window):return
            def ready(document):
                self.accept_ai_candidates(document,"ChatGPT subscription")
            self.work_on(lambda:siwc.recognize(self.source,self.siwc_session,model,consent=True),ready)
        self.status.set("正在连接官方账户并读取模型列表。")
        self.work_on(connect,connected)

    def browser_assist(self):
        if self.future is not None or not self.ai_review_ready():return
        from .browser_assist import create_task,prompt,import_reply
        import webbrowser
        try:task=create_task(self.source)
        except Exception as exc:self.status.set(str(exc));return
        dialog=tk.Toplevel(self.window);dialog.title("ChatGPT 网页辅助 · 无需 API Key");dialog.transient(self.window)
        previous=self.window.grab_current()
        pane=ttk.Frame(dialog,padding=10);pane.pack(fill="both",expand=True)
        ttk.Label(pane,text="1. 复制任务指令，打开 ChatGPT。2. 自行选择并上传同一张有权限的原图。3. 将返回的纯 JSON 粘贴到下方。不会自动上传、读取浏览器账号或执行模型返回代码。",wraplength=620).pack(anchor="w")
        instruction=prompt(task)
        text=tk.Text(pane,height=9,width=76,wrap="word")
        text.insert("1.0",instruction);text.configure(state="disabled");text.pack(fill="both",expand=True,pady=5)
        bar=ttk.Frame(pane);bar.pack(fill="x")
        def copy():
            dialog.clipboard_clear();dialog.clipboard_append(instruction)
            notice.set("已复制指令；请在网页手动附加原图。")
        ttk.Button(bar,text="复制任务指令",command=copy).pack(side="left",padx=3)
        ttk.Button(bar,text="打开 ChatGPT 网页",command=lambda:webbrowser.open("https://chatgpt.com/")).pack(side="left",padx=3)
        ttk.Label(pane,text="粘贴模型返回的 JSON（不要 Markdown 代码围栏）").pack(anchor="w",pady=4)
        reply=tk.Text(pane,height=10,width=76,wrap="word");reply.pack(fill="both",expand=True)
        notice=tk.StringVar(dialog,"所有导入标签默认未批准，坐标与内容必须核对。")
        ttk.Label(pane,textvariable=notice,wraplength=620).pack(anchor="w",pady=4)
        def close():
            dialog.destroy()
            if previous is not None and previous.winfo_exists():previous.grab_set()
        def apply():
            try:document=import_reply(self.source,task,reply.get("1.0","end-1c"))
            except Exception as exc:notice.set("导入失败："+str(exc));return
            try:self.accept_ai_candidates(document,"ChatGPT browser")
            except Exception as exc:notice.set("合并失败："+str(exc));return
            close()
        ttk.Button(pane,text="导入待审核文字",command=apply).pack(pady=6)
        dialog.protocol("WM_DELETE_WINDOW",close);dialog.grab_set()

    def detect_ai(self):
        if self.future is not None or not self.ai_review_ready():
            return
        from .ai_vision import suggest
        config=self.ai_config("vision")
        if not config:
            return
        base=config.base_url
        if not messagebox.askyesno("确认发送图片",
                "将向 "+base+" 发送当前示意图，可能产生费用。\n"
                "仅限有权限的非敏感图片；不可上传患者信息或未授权科研图。\n"
                "成功后将合并至当前识别清单，不自动批准新增候选。是否明确授权本次发送？",parent=self.window):
            return
        key=self.request_key(config)
        if not key:
            return
        folder,source=self.folder,self.source
        def run():
            with TemporaryDirectory(dir=folder) as temp:
                path=Path(temp)/"ai-review.json"
                suggest(source,path,config,key,consent=True)
                return ocr._json(path)
        def ready(document):
            self.accept_ai_candidates(document,"Compatible API")
        self.status.set("正在发送已授权示意图，等待 AI 文字候选。")
        self.work_on(run,ready)

    def show_review(self, document):
        self.review=document
        for i,row in enumerate(document["text_elements"]):
            self.tree.insert("", "end", iid=str(i), values=self.display_values(row))
        ids=self.tree.get_children()
        if ids:
            self.tree.selection_set(ids[0])
            self.selection()
        skipped=len(document.get("skipped_detections",[]))
        self.status.set(f"候选 {len(ids)} 条，未定位或跳过 {skipped} 条。请留意漏识别的标签；新增候选默认不回填。")

    def current(self):
        ids=self.tree.selection()
        return (ids[0],self.review["text_elements"][int(ids[0])]) if self.review and ids else (None,None)

    def selection(self, _event=None):
        if self.future is not None:
            if self.selected_key is not None and self.tree.selection()!= (self.selected_key,):
                self.tree.selection_set(self.selected_key)
            return
        key,row=self.current()
        if key != self.selected_key:
            self.capture_draft()
            self.selected_key=key
            text, approved = self.drafts.get(key, (row["content"],row["approved"])) if row else ("",False)
            self.edit.set(text)
            self.approved.set(approved)
        self.update_swatch(row)
        self.alternative_text.set("其他识别结果（仅供核对）："+ " / ".join(row.get("alternatives",[])) if row and row.get("alternatives") else "")
        if not self.view.get().startswith("detail"):self.view.set("source")
        self.draw()
        self.refresh()

    def display_values(self,row):
        values=list(ocr_values(row));actual=self.resolved_text.get(row.get("id"))
        if actual:
            values[2:5]=[actual["font"],actual["size"],actual["fill"]]
        return values

    def update_swatch(self,row):
        row=row or {};actual=self.resolved_text.get(row.get("id"),{})
        color=actual.get("fill") or row.get("vs_text_style",{}).get("fill")
        import re
        if not isinstance(color,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",color):color=None
        if color:
            rgb=[int(color[i:i+2],16) for i in (1,3,5)]
            self.color_swatch.configure(bg=color,fg="#000000" if sum(a*b for a,b in zip(rgb,(299,587,114)))>140000 else "#ffffff",text=color)
        else:self.color_swatch.configure(bg=self.window.cget("background"),fg="#444444",text="颜色：自动（回填时确定）")

    def next_low(self):
        if self.future is not None or self.review is None:return
        keys=list(self.tree.get_children())
        if not keys:return
        current=self.tree.selection()
        start=keys.index(current[0])+1 if current and current[0] in keys else 0
        for key in keys[start:]+keys[:start]:
            score=confidence(self.review["text_elements"][int(key)])
            if score is not None and score<95:
                self.tree.selection_set(key);self.tree.see(key);self.selection();return
        self.status.set("没有已知置信度低于95%的候选；未知或人工录入仍需核对。")

    def change_format(self,bulk):
        if self.future is not None or self.review is None:return
        from .text_table_ui import format_dialog
        key,row=self.current()
        if bulk:
            keys=[str(i) for i,r in enumerate(self.review["text_elements"]) if r["approved"]]
            if not keys:return
            initial={}
        else:
            if row is None:return
            keys=[key];initial=row.get("vs_text_style",{})
        value=format_dialog(self.window,initial,title=f"文字格式 · {len(keys)} 项")
        if value is None:return
        for k in keys:
            r=self.review["text_elements"][int(k)]
            # Single label: empty fields revert to automatic; bulk: merge
            # only explicitly chosen properties, retaining other attributes.
            r["vs_text_style"]={**r.get("vs_text_style",{}),**value} if bulk else value
            self.tree.item(k,values=self.display_values(r))
        self.update_swatch(self.current()[1]);self.invalidate();self.refresh()
        self.status.set("已记录用户格式；重新预览回填才会生成实际 SVG。")

    def capture_draft(self):
        key=self.selected_key
        if key is None or self.review is None:
            return
        row=self.review["text_elements"][int(key)]
        values=(self.edit.get(),self.approved.get())
        if values == (row["content"],row["approved"]):
            self.drafts.pop(key,None)
        else:
            self.drafts[key]=values

    def update_row(self):
        if self.future is not None:
            return
        key,row=self.current()
        if row is None:
            return
        content=self.edit.get()
        if not content.strip() or len(content)>512 or any(ord(c)<32 for c in content):
            self.status.set("请输入一行有效文字（最多 512 字符）。")
            return
        changed=row["content"]!=content or row["approved"]!=self.approved.get()
        row.update(content=content,approved=self.approved.get())
        self.drafts.pop(key,None)
        self.tree.item(key,values=self.display_values(row))
        if changed:
            self.invalidate()
        self.status.set("已更新此条校对。预览或保存前请核对箭头与标签位置。")
        self.refresh()
        return True

    def update_next(self):
        key,_=self.current()
        if not self.update_row():return
        following=self.tree.next(key)
        if following:
            self.tree.selection_set(following);self.tree.see(following);self.selection()
        else:self.status.set("已到最后一条。可继续核对或生成预览。")

    def begin_manual_box(self):
        if self.future is not None:return
        if self.manual_box_mode:self.cancel_manual_box();return
        self.manual_box_mode=True
        self.manual_start=None;self.manual_mapping=None
        self.view.set("source");self.draw()
        self.canvas.configure(cursor="crosshair");self.canvas.focus_set()
        self.manual_button.configure(text="取消框选")
        self.status.set("在左侧原图拖动框选文字，松开鼠标后输入内容；Esc 取消。无需先运行 OCR。")

    def cancel_manual_box(self,announce=True):
        if not self.manual_box_mode:return
        self.manual_box_mode=False;self.manual_start=None;self.manual_mapping=None
        self.canvas.delete("manual-label-box");self.canvas.configure(cursor="")
        self.manual_button.configure(text="框选录入文字")
        if announce:self.status.set("已取消文字框选。")

    def source_press(self,event):
        if not self.manual_box_mode:return self.pick_source_text(event)
        if self.future is not None or not self.source_hit_mapping:return
        x,y,sx,sy=self.source_hit_mapping
        if not (x<=event.x<=x+self.original.width*sx and y<=event.y<=y+self.original.height*sy):return
        self.manual_start=(event.x,event.y);self.manual_mapping=self.source_hit_mapping
        self.canvas.delete("manual-label-box")
        self.canvas.create_rectangle(event.x,event.y,event.x,event.y,outline="#2864dc",width=2,dash=(4,3),tags="manual-label-box")

    def source_drag(self,event):
        if not self.manual_box_mode or self.manual_start is None:return
        if self.manual_mapping!=self.source_hit_mapping:
            self.cancel_manual_box();return
        x,y,sx,sy=self.manual_mapping
        end=(min(max(event.x,x),x+self.original.width*sx),min(max(event.y,y),y+self.original.height*sy))
        self.canvas.coords("manual-label-box",*self.manual_start,*end)

    def source_release(self,event):
        if not self.manual_box_mode or self.manual_start is None:return
        if self.manual_mapping!=self.source_hit_mapping:
            self.cancel_manual_box();return
        from math import floor,ceil
        x,y,sx,sy=self.manual_mapping
        a,b=self.manual_start
        X,Y=self.original.size
        left=max(0,floor((min(a,event.x)-x)/sx));top=max(0,floor((min(b,event.y)-y)/sy))
        right=min(X,ceil((max(a,event.x)-x)/sx));bottom=min(Y,ceil((max(b,event.y)-y)/sy))
        self.cancel_manual_box(announce=False)
        if right-left<2 or bottom-top<2:
            self.status.set("文字框太小，请重新框选。");return
        self.add_manual(box=(left,top,right-left,bottom-top))

    def add_manual(self,*,box=None):
        if self.future is not None:return
        text=simpledialog.askstring("录入文字","输入框内的科研标签（单行）：",parent=self.window)
        if text is None:return
        if box is None:
            raw=simpledialog.askstring("原图文字范围","输入原图像素坐标 x,y,width,height：",parent=self.window)
            if raw is None:return
            try:box=tuple(float(v) for v in raw.split(","))
            except ValueError:self.status.set("坐标格式无效。");return
        try:
            review=self.review if self.review is not None else {"review_schema":ocr.SCHEMA,**ocr._identity(self.source),"text_elements":[]}
            row=ocr.add_manual_label(review,text,box)
            self.review=review
        except (ValueError,TypeError,KeyError) as exc:
            self.status.set(f"无法添加：{exc}");return
        index=str(len(self.review["text_elements"])-1)
        self.tree.insert("","end",iid=index,values=self.display_values(row))
        self.tree.selection_set(index);self.tree.see(index);self.selection()
        self.invalidate()
        self.status.set("已录入文字，请确认范围、内容和回填选项，再生成预览。")
        self.refresh()

    def preview_ai_edit(self):
        if self.future is not None or self.review is None:
            return
        from .ai_edit import MaskedCleaner
        config=self.ai_config("edit")
        if not config:
            return
        base=config.base_url
        if not messagebox.askyesno("授权本次图像编辑",
                "将向 "+base+" 发送原图及文字掩膜，可能计费。\n"
                "仅限有授权的非敏感示意图。不会上传原始实验数据。\n"
                "AI 仅用于核准文字区域；结果仍须对照原图核查。是否授权？",
                parent=self.window):
            return
        key=self.request_key(config)
        if not key:
            return
        self.preview(cleaner=MaskedCleaner(config,key,consent=True))

    def preview_professional(self):
        if self.future is not None or self.review is None:
            return
        if not messagebox.askyesno("授权小描专业识别",
                "将向官方 xiaomiao-ai.com 上传已校对去字的示意图。\n"
                "首次领取结果需1个额度，即使后续SVG验证失败也可能扣费。\n"
                "仅限有权限的非敏感示意图；不自动重试或再次提交。是否授权？",
                parent=self.window):
            return
        key=os.environ.get("VECTORSTUDIO_XIAOMIAO_KEY") or simpledialog.askstring(
            "小描密钥","密钥只用于本次任务，不保存：",show="*",parent=self.window)
        if not key:
            return
        from .professional import XiaomiaoClient
        try:
            client=XiaomiaoClient(key,consent=True)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        self.preview(professional=client)

    def preview_existing(self):
        if self.future is not None or self.trace_base is None or self.review is None:return
        self.capture_draft()
        if self.drafts:
            self.status.set("请先应用所有未提交的文字修改。");return
        if not messagebox.askyesno("局部恢复文字","仅处理已批准、纯色背景的水平文字框；框内旧轮廓会删除，必须核查没有误删图形。不会重新描摹整图。复杂背景可能跳过或拒绝。继续？",parent=self.window):return
        state=deepcopy(self.review);folder,source,base=self.folder,self.source,self.trace_base
        self.invalidate()
        def run():
            from .existing_trace_ocr import restore
            from .svg_document import SVGDocument
            dest=folder/"local-label-preview.svg";dest.unlink(missing_ok=True)
            path=folder/"approved.json";ocr._write_json(path,state)
            stats=restore(source,path,base,dest)
            return dest,SVGDocument(dest).preview(),stats
        self.status.set("正在局部清除已批准旧字并回填；现有底稿保留不变。")
        self.work_on(run,self.show_preview)

    def preview(self, *, cleaner=None, professional=None, fit_typography=False, flat_repair=False, protect_outside=False):
        if self.future is not None or self.review is None:
            return
        self.capture_draft()
        if self.drafts:
            self.status.set(f"还有 {len(self.drafts)} 条修改未应用；返回该行后点击「应用此条修改」。")
            return
        try:
            options=self.runtime_options()
        except ValueError as exc:
            self.status.set(str(exc))
            return
        state=deepcopy(self.review)
        self.invalidate()
        folder,source,quality=self.folder,self.source,self.quality
        def run():
            import resvg_py
            dest=folder/"preview.svg"
            dest.unlink(missing_ok=True)
            path=folder/"approved.json"
            ocr._write_json(path,state)
            runtime = ocr.LocalRuntime(*options)
            if protect_outside:
                from .cell_engine import LocalCellRuntime
                cell=LocalCellRuntime(self.cell_checkout,self.cell_python) if self.cell_checkout and self.cell_python else None
                stats=ocr.apply(source,path,dest,runtime,quality,engine=self.engine,cell_runtime=cell,fit_typography=fit_typography,protect_outside=True)
            elif professional is not None:
                stats=ocr.apply(source,path,dest,runtime,quality,engine="xiaomiao",professional=professional)
            elif self.engine == "free-svg":
                stats=(ocr.apply(source,path,dest,runtime,quality,fit_typography=True,**({"flat_repair":True} if flat_repair else {})) if fit_typography else
                       ocr.apply(source,path,dest,runtime,quality,cleaner=cleaner)
                       if cleaner else ocr.apply(source,path,dest,runtime,quality))
            else:
                from .cell_engine import LocalCellRuntime
                cell=LocalCellRuntime(self.cell_checkout,self.cell_python) if self.cell_checkout and self.cell_python else None
                stats=ocr.apply(source,path,dest,runtime,quality,engine=self.engine,cell_runtime=cell,cleaner=cleaner,**({"fit_typography":True} if fit_typography else {}),**({"flat_repair":True} if flat_repair else {}))
            with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(dest)))) as img:
                return dest,img.convert("RGBA"),stats
        self.status.set("正在生成本地 SVG 预览；校对只应用到工作副本。")
        self.work_on(run,self.show_preview)

    def show_preview(self, result):
        self.result,self.preview_image,stats=result
        self.preview_stats=stats
        from .svg_document import SVGDocument
        from .text_table import native_rows,recovery_audit
        result_doc=SVGDocument(self.result)
        self.resolved_text={r["id"]:r for r in native_rows(result_doc)}
        stats["text_recovery_audit"]=recovery_audit(result_doc,self.review["text_elements"])
        for key in self.tree.get_children():
            self.tree.item(key,values=self.display_values(self.review["text_elements"][int(key)]))
        self.update_swatch(self.current()[1])
        self.view.set("preview")
        self.draw()
        billing=stats.get("professional_billing")
        suffix=(f" 小描任务 {billing['job_id']}；扣费响应 {billing['charged']}。" if billing else "")
        if stats.get("mask_protection"):
            suffix+=f" 去字阶段恢复框外 {stats['mask_protection']['restored_outside_pixels']} 像素（矢量描摹仍需复核）。"
        if stats.get("flat_repair"):
            suffix+=f" 纯色背景修复 {stats['flat_repair']['modified_pixels']} 像素，请对比普通预览。"
        if stats.get("typography"):
            t=stats["typography"]
            suffix+=(f" 字体拟合 {t['fitted_labels']} 项，MAE {t['before_mae']:.3f}→{t['after_mae']:.3f}。" if t["applied"] else " 未应用字体拟合："+t["reason"]+"。")
        if stats.get("fusion"):suffix+=" 自动择优："+stats["fusion"]["winner"]+"。"
        audit=stats["text_recovery_audit"]
        suffix+=f" 审核通过 {audit['editable_exact_rows']}/{audit['approved_rows']} 条；未批准 {audit['not_approved_rows']} 条。原图未识别文字总量未知。"
        if stats.get("local_label_report"):
            q=stats["local_label_report"];suffix+=f" 保留底稿，跳过 {len(q['skipped'])} 条，框外变化 {q['outside_changed_pixels']} 像素。"
            self.status.set(f"局部恢复 {stats['restored_labels']} 条可编辑文字。请核对未恢复文字和原有图形。"+suffix)
        else:self.status.set(f"预览完成：{stats['restored_labels']} 条可编辑文字。请检查位置与图形后保存。"+suffix)

    def draw(self):
        canvas=self.canvas
        canvas.delete("all")
        mode=self.view.get()
        source=mode in {"source","detail-source"} or self.preview_image is None
        original=self.original if source else self.preview_image
        width,height=canvas.winfo_width(),canvas.winfo_height()
        available=(max(1,width-12),max(1,height-12))
        _,row=self.current()
        points=None
        if mode.startswith("detail") and row:
            from .review_crop import detail
            try:
                image,points,_=detail(original,row["ocr_polygon"],available)
            except ValueError:
                image=original.copy();image.thumbnail(available,Image.Resampling.LANCZOS)
        else:
            image=original.copy()
            image.thumbnail(available,Image.Resampling.LANCZOS)
        if points is None and row and source:
            points=[(a*image.width/original.width,b*image.height/original.height) for a,b in row["ocr_polygon"]]
        bg=Image.new("RGBA",image.size,"white")
        bg.alpha_composite(image.convert("RGBA"))
        self.photo=ImageTk.PhotoImage(bg,master=self.window)
        x,y=(width-image.width)//2,(height-image.height)//2
        canvas.create_image(x,y,image=self.photo,anchor="nw")
        self.source_hit_mapping=(x,y,image.width/original.width,image.height/original.height) if source and not mode.startswith("detail") else None
        if points:
            canvas.create_polygon([v for a,b in points for v in (x+a,y+b)],outline="#d14425",width=2,fill="")
        if mode in {"preview","detail-preview"} and self.preview_image is None:
            canvas.create_text(8,8,text="暂无回填预览，当前显示原图",anchor="nw",fill="#a02d16")

    def pick_source_text(self,event):
        if self.future is not None or self.review is None or not self.source_hit_mapping:return
        x,y,sx,sy=self.source_hit_mapping
        px,py=(event.x-x)/sx,(event.y-y)/sy
        hits=[]
        for key in self.tree.get_children():
            pts=self.review["text_elements"][int(key)].get("ocr_polygon",[])
            if not pts:continue
            a,b=min(v[0] for v in pts),min(v[1] for v in pts);A,B=max(v[0] for v in pts),max(v[1] for v in pts)
            if a<=px<=A and b<=py<=B:hits.append(((A-a)*(B-b),key))
        if hits:
            key=min(hits)[1];self.tree.selection_set(key);self.tree.see(key);self.selection()

    def open_quality(self):
        if not self.result or self.future is not None:return
        from .quality_dialog import QualityDialog
        try:
            if self.quality_dialog is None or not self.quality_dialog.window.winfo_exists():
                self.quality_dialog=QualityDialog(self.window,self.original,self.preview_image,
                    fusion=self.preview_stats.get("fusion"),stage="OCR 回填整图",stem=self.source.stem)
            else:self.quality_dialog.window.lift()
        except Exception as exc:self.status.set(f"质量分析失败：{exc}")

    def open_editor(self):
        if not self.result or self.future is not None:return
        self.capture_draft()
        if self.drafts:
            self.status.set("请先应用文字修改并重新预览。");return
        from .editor_dialog import EditorDialog
        try:
            if any(self.review.get(key)!=value for key,value in ocr._identity(self.source).items()):
                raise ValueError("原图已变化，请重新导入。")
            if self.editor_dialog is None or not self.editor_dialog.window.winfo_exists():
                result=self.result
                self.editor_dialog=EditorDialog(self.window,self.original,lambda p:shutil.copyfile(result,p),self.source.stem+"-OCR")
            else:self.editor_dialog.window.lift()
        except Exception as exc:self.status.set(f"无法打开编辑器：{exc}")

    def open_pptx(self):
        if not self.result or self.future is not None:
            return
        self.capture_draft()
        if self.drafts:
            self.status.set("有未应用的修改，请应用并重新预览后再导出。")
            return
        from .pptx_dialog import PPTXDialog
        try:
            if any(self.review.get(key)!=value for key,value in ocr._identity(self.source).items()):
                raise ValueError("原图已变化，请重新导入并校对。")
            if self.pptx_dialog is None or not self.pptx_dialog.window.winfo_exists():
                result=self.result
                self.pptx_dialog=PPTXDialog(self.window,lambda path:shutil.copyfile(result,path),
                                            self.source.stem+"-OCR")
            else:
                self.pptx_dialog.window.lift()
        except (OSError,ValueError,RuntimeError) as exc:
            self.status.set(f"未导出：{exc}")

    def save(self):
        if not self.result or self.future is not None:
            return
        self.capture_draft()
        if self.drafts:
            self.status.set("有未应用的修改，请应用并重新预览后再保存。")
            return
        audit=self.preview_stats.get("text_recovery_audit",{})
        if audit.get("approved_not_recovered",0) or audit.get("not_approved_rows",0):
            if not messagebox.askyesno("文字恢复尚未完整","当前存在未批准或未成功恢复的文字；原图也可能有漏识别文字。确认仍保存此版本？",parent=self.window):return
        name=filedialog.asksaveasfilename(parent=self.window,defaultextension=".svg",
                    filetypes=[("可编辑 SVG","*.svg")],initialfile=self.source.stem+"-OCR.svg",
                    confirmoverwrite=False)
        if not name:
            return
        destination=Path(name)
        try:
            if destination.suffix.lower()!=".svg":
                raise ValueError("请选择 SVG 文件名。")
            if any(self.review.get(key)!=value for key,value in ocr._identity(self.source).items()):
                raise ValueError("原图已变化，请重新导入并校对。")
            with TemporaryDirectory(prefix=".vectorstudio-",dir=destination.parent) as tmp:
                staged=Path(tmp)/"result.svg"
                shutil.copyfile(self.result,staged)
                ocr._publish(staged,destination)
        except (OSError,ValueError) as exc:
            self.status.set(f"未保存：{exc}。不会覆盖已有文件。")
        else:
            self.status.set(f"已保存 {destination.name}。")

    def close(self):
        if self.editor_dialog is not None and self.editor_dialog.window.winfo_exists() and not self.editor_dialog.close():return False
        if self.pptx_dialog is not None and self.pptx_dialog.window.winfo_exists():
            if not self.pptx_dialog.close():
                return False
        if self.future is not None:
            self.status.set("本地处理尚未完成，请等待结束再关闭。")
            return False
        self.pool.shutdown(wait=False)
        self.work.cleanup()
        self.window.destroy()
        self.photo=None
        self.status=self.checkout=self.home=self.view=self.edit=self.approved=None
        return True
