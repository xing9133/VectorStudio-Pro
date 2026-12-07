"""Desktop AI scene workbench: separate proposals, review, and native generation."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from .ai_scene import loads,dumps,MODES
from .ai_templates import mechanism,workflow
from .ai_layout import build
from .ai_provider import propose
from .ai_patch import proposal_from_instruction,apply
from .asset_library import Library

class AIDrawDialog:
    def __init__(self,parent,on_open,*,experimental=False,bound_inputs=None,bound_workspace=None):
        self.bound_inputs=bound_inputs;self.bound_workspace=bound_workspace
        self.on_open=on_open;self.parent=parent;self.pool=ThreadPoolExecutor(max_workers=1);self.future=None;self.timer=None
        self.window=w=tk.Toplevel(parent);w.title("AI 科研绘图 · 审阅后生成");w.geometry("980x760");w.transient(parent)
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.status=tk.StringVar(w,"已绑定当前复刻图快照；默认不调用远程模型。" if bound_inputs else "先选择原图及高保真 SVG；默认不调用远程模型。")
        self.controls=[];self.chatgpt_session=None;self.subscription_model=tk.StringVar(w,"")
        core=self.core_panel=ttk.Frame(w,padding=16)
        ttk.Label(core,text="科研图形语义重建",font=("TkDefaultFont",14,"bold")).pack(anchor="w",pady=(0,8))
        ttk.Label(core,text="从已有高保真 SVG 开始。AI 提出对象位置，本地分组并检查；当前只保证候选，不保证完整分割。",wraplength=720).pack(anchor="w")
        for title,items in (
            ("1 识别与分组（Codex 默认）",(("AI 通用对象识别",self.semantic_propose),("导入视觉模型 JSON",self.semantic_import_reply),("审阅后生成对象组",self.semantic_apply))),
            ("2 可选精细分割（SAM 已单独安装时使用）",(("SAM 精细轮廓",self.semantic_refine_masks),("审阅掩膜并分组",self.semantic_apply_masks))),
            ("3 修复已有 SVG 与管理素材",(("SVG 局部精修",self.local_svg_edit),("生成素材仓库",self.open_vault),("导入已有 SVG",self.import_image_svg),("TT 2.6 SVG 缓存",self.import_tt_svg)))):
            frame=ttk.LabelFrame(core,text=title,padding=10);frame.pack(fill="x",pady=6)
            for label,fn in items:
                button=ttk.Button(frame,text=label,command=fn);button.pack(side="left",padx=4);self.controls.append(button)
        auth=ttk.LabelFrame(core,text="可选 ChatGPT 授权（独立于 Codex CLI 登录）",padding=10);auth.pack(fill="x",pady=6)
        for label,fn in (("ChatGPT 登录",self.chatgpt_login),("恢复本地授权",self.chatgpt_resume)):
            button=ttk.Button(auth,text=label,command=fn);button.pack(side="left",padx=4);self.controls.append(button)
        self.subscription_picker=ttk.Combobox(auth,textvariable=self.subscription_model,values=[],state="readonly",width=24)
        self.subscription_picker.pack(side="left",padx=4);self.controls.append(self.subscription_picker)
        ttk.Label(core,text="Codex 识别只需要已登录的本地 Codex CLI；无需这里的 ChatGPT 实验授权或 DeepSeek 密钥。",wraplength=720).pack(anchor="w",pady=4)
        switch=ttk.Frame(w,padding=(12,6));switch.pack(side="top",fill="x")
        self.switch_button=ttk.Button(switch,text="高级实验功能…",command=self.toggle_experiments)
        self.switch_button.pack(side="right");self.controls.append(self.switch_button)
        ttk.Label(w,textvariable=self.status,wraplength=900,padding=8).pack(side="bottom",fill="x")
        p=self.experiment_panel=ttk.Frame(w,padding=10)
        self.mode=tk.StringVar(w,"mechanism");self.title=tk.StringVar(w,"Scientific illustration")
        self.provider=tk.StringVar(w,"openai");self.model=tk.StringVar(w,"");self.endpoint=tk.StringVar(w,"");self.key_env=tk.StringVar(w,"")
        self.consent=tk.BooleanVar(w,False);self.review=tk.BooleanVar(w,False)
        self.asset_first=tk.BooleanVar(w,True);self.catalog_download=tk.BooleanVar(w,False)
        def entry(label,var,values=None):
            row=ttk.Frame(p);row.pack(fill="x",pady=2)
            ttk.Label(row,text=label,width=16).pack(side="left")
            widget=ttk.Combobox(row,textvariable=var,values=values,state="readonly") if values else ttk.Entry(row,textvariable=var)
            widget.pack(fill="x",expand=True,side="left");self.controls.append(widget)
        entry("绘图类型",self.mode,MODES);entry("标题",self.title)
        ttk.Label(p,text="输入描述；离线机制图使用 A -> B / A -| B / ? A -> B；技术路线每行一步。").pack(anchor="w")
        self.description=tk.Text(p,height=6,wrap="word");self.description.pack(fill="x")
        provider_bar=ttk.Frame(p);provider_bar.pack(fill="x",pady=4)
        for name,var,choices,width in (("服务",self.provider,("openai","deepseek","compatible"),12),("模型",self.model,None,20),("兼容端点",self.endpoint,None,28),("密钥环境变量",self.key_env,None,18)):
            ttk.Label(provider_bar,text=name).pack(side="left",padx=2)
            widget=ttk.Combobox(provider_bar,textvariable=var,values=choices,state="readonly",width=width) if choices else ttk.Entry(provider_bar,textvariable=var,width=width)
            widget.pack(side="left");self.controls.append(widget)
        ttk.Checkbutton(p,text="允许向选择的服务发送输入文本；局部修改还会发送当前 JSON（不发送本地图片或密钥内容到提示词）",variable=self.consent).pack(anchor="w")
        bar=ttk.Frame(p);bar.pack(fill="x")
        for label,fn in (("离线构建",self.offline),("AI 提案",self.remote),("AI 局部修改提案",self.remote_edit),("加载 JSON",self.load),("另存 JSON",self.save)):
            btn=ttk.Button(bar,text=label,command=fn);btn.pack(side="left",padx=3);self.controls.append(btn)
        subscription_bar=ttk.Frame(p);subscription_bar.pack(fill="x",pady=3)
        for label,fn in (("ChatGPT 登录",self.chatgpt_login),("恢复本地授权",self.chatgpt_resume),("ChatGPT 智能构图",self.chatgpt_layout),("缺失素材批次",self.chatgpt_batch)):
            button=ttk.Button(subscription_bar,text=label,command=fn);button.pack(side="left",padx=3);self.controls.append(button)
        self.experimental_subscription_picker=ttk.Combobox(subscription_bar,textvariable=self.subscription_model,values=[],state="readonly",width=20)
        self.experimental_subscription_picker.pack(side="left");self.controls.append(self.experimental_subscription_picker)
        button=ttk.Button(subscription_bar,text="生成素材仓库",command=self.open_vault);button.pack(side="left",padx=3);self.controls.append(button)
        review_bar=ttk.Frame(p);review_bar.pack(fill="x",pady=3)
        button=ttk.Button(review_bar,text="复杂场景工作台",command=self.complex_workbench);button.pack(side="left",padx=3);self.controls.append(button)
        button=ttk.Button(review_bar,text="Codex / DeepSeek 绘图",command=self.codex_drawing);button.pack(side="left",padx=3);self.controls.append(button)
        button=ttk.Button(review_bar,text="SVG 局部精修",command=self.local_svg_edit);button.pack(side="left",padx=3);self.controls.append(button)
        for label,fn in (("ChatGPT 素材视觉筛选",self.visual_asset_review),("恢复待生成批次",self.resume_manual_batch)):
            button=ttk.Button(review_bar,text=label,command=fn);button.pack(side="left",padx=3);self.controls.append(button)
        image_bar=ttk.Frame(p);image_bar.pack(fill="x",pady=3)
        from .image_svg import MODELS
        self.image_model=tk.StringVar(w,MODELS[0])
        ttk.Label(image_bar,text="精细图像模型").pack(side="left")
        chooser=ttk.Combobox(image_bar,textvariable=self.image_model,values=MODELS,state="readonly",width=28);chooser.pack(side="left");self.controls.append(chooser)
        for label,fn in (("直接生成 SVG",lambda:self.image_svg("figure")),("生成单个矢量素材",lambda:self.image_svg("asset")),("导入图像模型 SVG",self.import_image_svg),("TT 2.6 SVG 缓存",self.import_tt_svg)):
            button=ttk.Button(image_bar,text=label,command=fn);button.pack(side="left",padx=3);self.controls.append(button)
        ttk.Label(p,text="待审阅场景（可手工修改 JSON；科研关系与素材授权须自行核对）").pack(anchor="w",pady=4)
        self.scene=tk.Text(p,height=15,wrap="none");self.scene.pack(fill="both",expand=True)
        self.scene.bind("<<Modified>>",self.modified)
        ttk.Checkbutton(p,text="素材优先：先检索本地及 SVG 目录，保留明确指定的原生结构",variable=self.asset_first).pack(anchor="w")
        ttk.Checkbutton(p,text="允许从已同步目录按需下载候选 SVG（不调用付费绘图模型）",variable=self.catalog_download).pack(anchor="w")
        plan_button=ttk.Button(p,text="预检素材覆盖及候选",command=self.preview_assets);plan_button.pack(anchor="w");self.controls.append(plan_button)
        ttk.Checkbutton(p,text="我已核对绘图关系与场景内容，理解这不是实验结果。",variable=self.review).pack(anchor="w")
        btn=ttk.Button(p,text="生成并打开可编辑矢量图",command=self.render);btn.pack(anchor="e",pady=5);self.controls.append(btn)
        self.experiments_visible=False
        self.set_experimental(experimental)
    def set_experimental(self,enabled):
        if self.future is not None:raise ValueError("任务运行中不能切换工作台")
        self.experiments_visible=bool(enabled)
        self.core_panel.pack_forget();self.experiment_panel.pack_forget()
        if self.experiments_visible:
            self.experiment_panel.pack(fill="both",expand=True)
            self.window.title("高级实验功能 · 原创绘图（非核心）")
            self.switch_button.configure(text="返回语义重建")
            self.window.geometry("980x760")
        else:
            self.core_panel.pack(fill="both",expand=True)
            self.window.title("AI 语义重建 · 高保真复刻")
            self.switch_button.configure(text="高级实验功能…")
            self.window.geometry("820x560")
    def toggle_experiments(self):
        if not self.experiments_visible and not messagebox.askyesno("高级实验功能","自由绘图、构图和直接生成 SVG 暂停重点开发。仍可实验使用；模型调用需要另行授权。是否打开？",parent=self.window):return
        self.set_experimental(not self.experiments_visible)
    def modified(self,_=None):
        if self.scene.edit_modified():
            self.review.set(False);self.scene.edit_modified(False)
    def display(self,scene):
        self.scene.delete("1.0","end");self.scene.insert("1.0",dumps(scene));self.review.set(False);self.status.set("已生成待审阅 JSON。")
    def current(self):return loads(self.scene.get("1.0","end").strip())
    def offline(self):
        try:
            mode=self.mode.get();raw=self.description.get("1.0","end").strip()
            if mode=="mechanism":scene=mechanism(self.title.get(),raw)
            elif mode=="workflow":scene=workflow(self.title.get(),[s.strip() for s in raw.splitlines() if s.strip()])
            else:raise ValueError("图形摘要请加载结构化 JSON 或使用 AI 提案")
            self.display(scene)
        except Exception as exc:messagebox.showerror("未生成",str(exc),parent=self.window)
    def config(self):
        provider=self.provider.get()
        return {"provider":provider,"model":self.model.get().strip(),"endpoint":self.endpoint.get().strip() or None if provider=="compatible" else None,"key_env":self.key_env.get().strip() or None if provider=="compatible" else None,"consent":self.consent.get()}
    def remote(self):
        try:
            cfg=self.config();mode=self.mode.get();text=self.description.get("1.0","end").strip()
            if not cfg["consent"]:raise ValueError("须明确授权文本发送")
            self.start(lambda:propose(text,mode=mode,**cfg),self.display)
        except Exception as exc:messagebox.showerror("未发送",str(exc),parent=self.window)
    def remote_edit(self):
        try:
            cfg=self.config();scene=self.current();text=self.description.get("1.0","end").strip()
            if not cfg["consent"]:raise ValueError("须明确授权场景及修改指令发送")
            self.start(lambda:apply(scene,proposal_from_instruction(scene,text,**cfg)),self.display)
        except Exception as exc:messagebox.showerror("未发送",str(exc),parent=self.window)
    def image_svg(self,purpose):
        from .image_svg import generate
        try:
            if not self.consent.get():raise ValueError("须明确授权将绘图描述发送给 OpenAI")
            brief=self.description.get("1.0","end").strip()
            model=self.image_model.get()
            self.start(lambda:generate(brief,model=model,purpose=purpose,consent=True),self.image_result)
        except Exception as exc:messagebox.showerror("未生成",str(exc),parent=self.window)
    def import_tt_svg(self):
        from .tt_svg_import import import_svg
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("Downloaded TT Image 2.6 SVG","*.svg")])
        if not path:return
        def job():return import_svg(path,Library(),purpose="figure")
        def done(result):
            doc,report=result
            self.show_retrieval(report)
            self.on_open(doc)
            self.status.set("原始 SVG 已缓存；独立素材请在生成素材仓库登记并审核。")
        try:self.start(job,done)
        except Exception as exc:messagebox.showerror("未导入",str(exc)[:400],parent=self.window)
    def import_image_svg(self):
        from .image_svg import accept_svg,MAX_ASSET
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("SVG vector artwork","*.svg")])
        if not path:return
        def job():
            with Path(path).open("rb") as f:data=f.read(MAX_ASSET+1)
            doc,report=accept_svg(data)
            return doc,report,data
        self.start(job,self.image_result)
    def image_result(self,result):
        doc,report,data=result
        messagebox.showinfo("矢量导入报告","原生对象 "+str(report["editable_objects"])+"；独立文字 "+str(report["live_text_count"])+"；无位图。尚未核验语义分组、科学关系与视觉质量。",parent=self.window)
        self.on_open(doc)
    def load(self):
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("Scene JSON","*.json")])
        if path:
            try:
                with Path(path).open("rb") as f:self.display(loads(f.read(128*1024+1)))
            except Exception as exc:messagebox.showerror("无法加载",str(exc),parent=self.window)
    def save(self):
        try:
            scene=self.current();path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".json")
            if path:
                with Path(path).open("x",encoding="utf-8") as f:f.write(dumps(scene))
                self.status.set("已另存场景。")
        except Exception as exc:messagebox.showerror("未保存",str(exc),parent=self.window)
    def chatgpt_login(self):
        from .siwc import sign_in,list_models
        remember=messagebox.askyesnocancel("ChatGPT 登录","在系统浏览器完成官方登录。是否在本机保存可续期授权（Windows 凭据保护）？选择否仅保留本次会话。",parent=self.window)
        if remember is None:return
        def job():
            session=sign_in(consent=True,remember=remember)
            return session,list_models(session)
        self.start(job,self.subscription_ready)
    def chatgpt_resume(self):
        from .siwc import resume,list_models
        def job():
            session=resume(consent=True)
            if session is None:raise ValueError("本机没有保存的授权")
            return session,list_models(session)
        self.start(job,self.subscription_ready)
    def subscription_ready(self,result):
        self.chatgpt_session,models=result
        ids=[key for key,_ in models];self.subscription_picker.configure(values=ids)
        self.experimental_subscription_picker.configure(values=ids)
        if ids:self.subscription_model.set(ids[0])
        self.status.set("已取得订阅授权；请选择可用模型。尚未验证实际推理额度。")
    def chatgpt_layout(self):
        try:
            if self.chatgpt_session is None:raise ValueError("先完成 ChatGPT 登录授权")
            if not messagebox.askyesno("发送构图数据","将当前场景文字和本地渲染预览发送至官方 ChatGPT 推理接口；不会发送原始论文或素材库文件。确认？",parent=self.window):return
            from .siwc_layout import propose_layout
            scene=self.current();session=self.chatgpt_session;model=self.subscription_model.get()
            def job():
                lib=Library()
                doc,_=build(scene,lib)
                revised,patch=propose_layout(scene,session,model,consent=True,preview=doc.preview())
                _,report=build(revised,lib)
                return revised,report
            self.start(job,self.layout_ready)
        except Exception as exc:messagebox.showerror("未构图",str(exc),parent=self.window)
    def layout_ready(self,result):
        revised,report=result
        self.display(revised)
        self.status.set("已生成待审阅构图；布局提示 "+str(len(report["warnings"]))+" 项。科学关系未修改。")
    def codex_drawing(self):
        from tkinter import simpledialog
        from .scientific_codex import execute
        from .svg_document import SVGDocument
        try:
            if not self.review.get():raise ValueError("先核对当前场景及科学关系")
            scene=self.current();brief=self.description.get("1.0","end").strip()
            mode=simpledialog.askstring("Codex 绘图模式","original：原创/参考图引导；reconstruct：高保真复刻及精修",initialvalue="original",parent=self.window)
            if mode is None:return
            if mode not in ("original","reconstruct"):raise ValueError("请输入 original 或 reconstruct")
            reference=None;draft=None;trace_first=False
            if mode=="reconstruct" or messagebox.askyesno("参考图","是否选择视觉参考图？",parent=self.window):
                reference=filedialog.askopenfilename(parent=self.window,filetypes=[("Schematic image","*.png *.jpg *.jpeg")])
                if not reference:return
            if mode=="reconstruct":
                choice=messagebox.askyesnocancel("复刻起点","是：使用现有 SVG 草稿；否：先用本地高保真引擎自动描摹；取消：不开始任务。",parent=self.window)
                if choice is None:return
                if choice:
                    draft=filedialog.askopenfilename(parent=self.window,filetypes=[("SVG","*.svg")])
                    if not draft:return
                else:trace_first=True
            provider=simpledialog.askstring("矢量绘图引擎","codex（默认，使用已登录账户）或 deepseek（独立按量计费 API）",initialvalue="codex",parent=self.window)
            if provider is None:return
            binary=None;model="deepseek-flash"
            if provider=="codex":
                binary=simpledialog.askstring("Codex CLI","已登录的本地 Codex 原生可执行文件路径；留空自动寻找 PATH",parent=self.window)
                if binary is None:return
            elif provider=="deepseek":
                model=simpledialog.askstring("DeepSeek 模型","deepseek-flash（支持参考图）或 deepseek-v4-pro（文本）",initialvalue="deepseek-flash",parent=self.window)
                if model is None:return
                if model not in ("deepseek-flash","deepseek-v4-pro") or (reference and model!="deepseek-flash"):raise ValueError("模型不支持当前任务")
            else:raise ValueError("未知绘图引擎")
            parent=filedialog.askdirectory(parent=self.window,title="选择成图保存位置")
            if not parent:return
            name=simpledialog.askstring("输出目录","新目录名称（不可覆盖旧项目）",initialvalue="codex-figure",parent=self.window)
            if not name:return
            if Path(name).name!=name or name in (".",".."):raise ValueError("请输入单一目录名")
            output=Path(parent)/name
            message="允许已登录 Codex 读取本次科研场景、选定素材及参考图/草稿，可能消耗账户额度。不会自动切换付费接口。"
            if provider=="deepseek":message="向 DeepSeek 官方 API 发送本次科研场景、选定 SVG 和参考图，按 token 计费（输出上限 16384 token）；不自动重试。使用本地 DEEPSEEK_API_KEY 环境变量。"
            if not messagebox.askyesno("绘图授权",message+" 请确认资料可发送。",parent=self.window):return
            def job():
                return execute(scene,output,library=Library(),binary=binary or None,mode=mode,brief=brief,reference=reference,draft=draft,trace_first=trace_first,provider=provider,model=model,consent=True)
            def done(report):
                self.status.set("AI 矢量候选已保存；请检查科研关系、原图相似度及图层。")
                self.show_retrieval(report)
                self.on_open(SVGDocument(output/"drawing.svg"))
            self.start(job,done)
        except Exception as exc:messagebox.showerror("Codex 绘图未完成",str(exc)[:400],parent=self.window)
    def semantic_inputs(self):
        if self.bound_inputs is not None:return self.bound_inputs
        reference=filedialog.askopenfilename(parent=self.window,title="选择与复刻 SVG 对齐的原始参考图",filetypes=[("Reference","*.png *.jpg *.jpeg *.webp")])
        if not reference:return None
        svg=filedialog.askopenfilename(parent=self.window,title="选择原始高保真复刻 SVG",filetypes=[("SVG","*.svg")])
        return (Path(reference),Path(svg)) if svg else None
    def semantic_folder(self,default):
        from tkinter import simpledialog
        parent=filedialog.askdirectory(parent=self.window,title="选择本地保存位置")
        if not parent:return None
        name=simpledialog.askstring("输出目录","输入新目录名（不覆盖已有项目）",initialvalue=default,parent=self.window)
        if not name:return None
        if Path(name).name!=name or name in (".",".."):raise ValueError("输入单一目录名")
        output=Path(parent)/name
        if output.exists() or output.is_symlink():raise ValueError("请选择新目录")
        return output
    def semantic_propose(self):
        from tkinter import simpledialog
        from .semantic_ai import propose,save_proposal
        try:
            inputs=self.semantic_inputs()
            if not inputs:return
            provider=simpledialog.askstring("视觉识别模型","codex（默认）或 deepseek（按量计费）",initialvalue="codex",parent=self.window)
            if provider is None:return
            if provider not in ("codex","deepseek"):raise ValueError("未知模型渠道")
            binary=None
            if provider=="codex":
                binary=simpledialog.askstring("Codex CLI","已登录的本地原生 Codex 程序路径，留空自动查找",initialvalue=getattr(self,"configured_codex",""),parent=self.window)
                if binary is None:return
            folder=self.semantic_folder("semantic-proposal")
            if folder is None:return
            msg="仅发送参考图预览（不上传 SVG 源码），可能消耗 Codex 账户额度。"
            if provider=="deepseek":msg="向 DeepSeek Flash 官方 API 发送参考图预览，按量计费，输出上限8192 tokens，不自动重试。"
            if not messagebox.askyesno("识别授权",msg+" 请确认资料可发送。",parent=self.window):return
            def job():
                manifest,transport,preview=propose(*inputs,provider=provider,binary=binary or None,consent=True)
                save_proposal(folder,manifest,transport,preview)
                return manifest,preview
            def done(result):
                from PIL import ImageTk
                manifest,preview=result
                w=tk.Toplevel(self.window);w.title("待审阅对象轮廓 · 未应用")
                preview.thumbnail((1000,650));photo=ImageTk.PhotoImage(preview,master=w)
                label=ttk.Label(w,image=photo);label.image=photo;label.pack()
                text=tk.Text(w,height=10,wrap="word");text.pack(fill="both",expand=True)
                lines=[str(i+1)+". "+r["label"] for i,r in enumerate(manifest["regions"])]
                lines+=["未解决："+n for n in manifest["unresolved"]]
                text.insert("1.0","\n".join(lines)+"\n\n请核对 review.png 与 proposal.json，可手工修订坐标，再选择“审阅后生成对象组”。")
                text.configure(state="disabled")
                self.status.set("候选已保存至 "+str(folder)+"；尚未修改 SVG。")
            self.start(job,done)
        except Exception as exc:messagebox.showerror("识别未完成",str(exc)[:400],parent=self.window)
    def semantic_import_reply(self):
        from .semantic_ai import import_reply,save_proposal,INSTRUCTIONS
        try:
            inputs=self.semantic_inputs()
            if not inputs:return
            w=tk.Toplevel(self.window);w.title("外部视觉模型识别指令");w.transient(self.window)
            ttk.Label(w,text="可将原图和以下指令交给支持视觉输入的模型。保存其纯 JSON 回复；不要提供 SVG 源码。",wraplength=760).pack(padx=10,pady=8)
            text=tk.Text(w,width=95,height=20,wrap="word");text.pack(fill="both",expand=True,padx=10)
            text.insert("1.0",INSTRUCTIONS);text.configure(state="disabled")
            def copy_prompt():
                w.clipboard_clear();w.clipboard_append(INSTRUCTIONS)
            def choose():
                path=filedialog.askopenfilename(parent=w,title="选择外部模型的 JSON 回复",filetypes=[("JSON","*.json")])
                if not path:return
                try:
                    manifest,transport,preview=import_reply(*inputs,path)
                    if not self.semantic_mask_review([("外部模型候选轮廓",preview)],"核对外部轮廓"):return
                    folder=self.semantic_folder("external-semantic-proposal")
                    if folder is None:return
                    save_proposal(folder,manifest,transport,preview)
                    self.status.set("外部候选已保存；未修改 SVG，可继续 SAM 分割或审阅分组。")
                    w.destroy()
                except Exception as exc:messagebox.showerror("导入未完成",str(exc)[:400],parent=w)
            bar=ttk.Frame(w);bar.pack(pady=8)
            ttk.Button(bar,text="复制识别指令",command=copy_prompt).pack(side="left",padx=4)
            ttk.Button(bar,text="导入 JSON",command=choose).pack(side="left",padx=4)
        except Exception as exc:messagebox.showerror("导入未完成",str(exc)[:400],parent=self.window)

    def semantic_apply(self):
        from .semantic_ai import apply_reviewed,review_manifest
        from .local_svg_patch import parse
        from .svg_document import SVGDocument,xml
        import json
        try:
            inputs=self.semantic_inputs()
            if not inputs:return
            path=filedialog.askopenfilename(parent=self.window,title="选择已审阅的 proposal.json",filetypes=[("JSON","*.json")])
            if not path:return
            with open(path,"rb") as f:manifest=parse(f.read(65537))
            folder=self.semantic_folder("semantic-grouped")
            if folder is None:return
            from PIL import ImageTk
            _,_,preview=review_manifest(*inputs,manifest)
            preview.thumbnail((950,600));w=tk.Toplevel(self.window);w.title("最终审阅 · 当前轮廓")
            photo=ImageTk.PhotoImage(preview,master=w);label=ttk.Label(w,image=photo);label.image=photo;label.pack()
            details=tk.Text(w,height=8,wrap="word");details.pack(fill="both",expand=True)
            details.insert("1.0","\n".join(str(i+1)+". "+r["label"] for i,r in enumerate(manifest["regions"])));details.configure(state="disabled")
            approved=tk.BooleanVar(w,False)
            def approve():approved.set(True);w.destroy()
            ttk.Button(w,text="确认当前轮廓，生成保守对象组",command=approve).pack(pady=8)
            w.transient(self.window);w.grab_set();self.window.wait_window(w)
            if not approved.get():return
            def job():
                root,report=apply_reviewed(*inputs,manifest,confirmed=True)
                folder.mkdir(exist_ok=False);out=folder/"grouped.svg";out.write_bytes(xml(root))
                doc=SVGDocument(out)
                from .semantic_regions import same
                if not same(doc.preview(),SVGDocument(inputs[1]).preview()):raise ValueError("重开像素校验失败")
                doc.preview().save(folder/"preview.png")
                (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
                return doc,report
            def done(result):
                doc,report=result;self.show_retrieval(report);self.on_open(doc)
                self.status.set("分组候选已保存；请逐个移动核对残留。")
            self.start(job,done)
        except Exception as exc:messagebox.showerror("分组未完成",str(exc)[:400],parent=self.window)
    def semantic_refine_masks(self):
        from tkinter import simpledialog
        from .semantic_masks import CONFIGS,load_predictor,refine,save_masks
        from .semantic_ai import review_manifest
        from .local_svg_patch import parse
        from .fusion import sha
        try:
            inputs=self.semantic_inputs()
            if not inputs:return
            path=filedialog.askopenfilename(parent=self.window,title="选择已核对的 AI proposal.json",filetypes=[("JSON","*.json")])
            if not path:return
            with open(path,"rb") as f:manifest=parse(f.read(65537))
            _,_,preview=review_manifest(*inputs,manifest)
            if not manifest["regions"]:raise ValueError("没有可分割对象")
            if not self.semantic_mask_review([("AI 初始定位",preview)],"确认初始位置"):return
            checkpoint=filedialog.askopenfilename(parent=self.window,title="选择已安装的可信官方 SAM 2.1 权重",filetypes=[("SAM checkpoint","*.pt *.pth")])
            if not checkpoint:return
            size=simpledialog.askstring("SAM 2.1 模型配置","t / s / b+ / l；需和权重匹配",initialvalue="t",parent=self.window)
            if size is None:return
            choices=dict(zip(("t","s","b+","l"),CONFIGS))
            if size not in choices:raise ValueError("未知模型配置")
            device=simpledialog.askstring("运行设备","cpu 或 cuda（已安装兼容运行库）",initialvalue="cpu",parent=self.window)
            if device is None:return
            if device not in ("cpu","cuda"):raise ValueError("未知设备")
            output=self.semantic_folder("semantic-masks")
            if output is None:return
            if not messagebox.askyesno("本地分割","只在本地运行已安装的 SAM 2.1；不会自动下载权重或调用付费模型。仅加载可信官方权重。继续？",parent=self.window):return
            def job():
                digest=sha(checkpoint)
                model=load_predictor(checkpoint,choices[size],device)
                binding,entries,im=refine(*inputs,manifest,model,confirmed=True)
                if sha(checkpoint)!=digest:raise ValueError("模型文件已变化")
                return save_masks(output,binding,entries,im,provenance={"provider":"local_sam2","config":choices[size],"checkpoint_sha256":digest,"device":device})
            def done(result):
                self.show_retrieval(result)
                self.status.set("本地掩膜候选已保存至 "+str(output)+"；请审阅后再分组。")
            self.start(job,done)
        except Exception as exc:messagebox.showerror("分割未完成",str(exc)[:400],parent=self.window)
    def semantic_mask_review(self,rows,title):
        from PIL import ImageTk
        if not rows:return False
        w=tk.Toplevel(self.window);w.title(title);w.transient(self.window)
        checked=set();approved=tk.BooleanVar(self.window,False);idx=tk.IntVar(w,0)
        caption=tk.StringVar(w);image=ttk.Label(w);image.pack()
        ttk.Label(w,textvariable=caption,wraplength=900).pack(pady=3)
        bar=ttk.Frame(w);bar.pack(fill="x")
        def confirm():
            if len(checked)!=len(rows):return
            approved.set(True);w.destroy()
        button=ttk.Button(w,text="确认所有当前轮廓",command=confirm,state="disabled");button.pack(pady=4)
        def show():
            i=idx.get();label,im=rows[i];im=im.copy();im.thumbnail((950,590))
            photo=ImageTk.PhotoImage(im,master=w);image.configure(image=photo);image.image=photo
            caption.set(f"{i+1}/{len(rows)} · {label} · 已审阅 {len(checked)}/{len(rows)}")
            button.configure(state="normal" if len(checked)==len(rows) else "disabled")
        def step(offset):
            idx.set((idx.get()+offset)%len(rows));show()
        def mark():
            checked.add(idx.get());show()
        ttk.Button(bar,text="上一个",command=lambda:step(-1)).pack(side="left",padx=4)
        ttk.Button(bar,text="当前轮廓已核对",command=mark).pack(side="left",padx=4)
        ttk.Button(bar,text="下一个",command=lambda:step(1)).pack(side="left",padx=4)
        ttk.Button(bar,text="取消",command=w.destroy).pack(side="right",padx=4)
        show();w.grab_set();self.window.wait_window(w)
        return approved.get()
    def semantic_apply_masks(self):
        from .semantic_masks import review_masks,apply_masks
        from .svg_document import SVGDocument
        from .fusion import sha
        try:
            inputs=self.semantic_inputs()
            if not inputs:return
            path=filedialog.askopenfilename(parent=self.window,title="选择 masks.json",filetypes=[("JSON","*.json")])
            if not path:return
            digest=sha(path);rows=review_masks(*inputs,path)
            if sha(path)!=digest:raise ValueError("掩膜清单已变化")
            if not self.semantic_mask_review(rows,"逐一审阅真实像素掩膜"):return
            output=self.semantic_folder("semantic-mask-grouped")
            if output is None:return
            def job():
                if sha(path)!=digest:raise ValueError("审阅后掩膜清单已变化")
                report=apply_masks(*inputs,path,output,confirmed=True)
                return SVGDocument(output/"grouped.svg"),report
            def done(result):
                doc,report=result;self.show_retrieval(report);self.on_open(doc)
                self.status.set("已保存对象候选及移除/未覆盖诊断图；完整提取需进一步核对。")
            self.start(job,done)
        except Exception as exc:messagebox.showerror("掩膜分组未完成",str(exc)[:400],parent=self.window)
    def local_svg_edit(self):
        from .local_edit_dialog import LocalEditDialog
        from .svg_document import SVGDocument
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("Existing editable SVG","*.svg")])
        if not path:return
        try:LocalEditDialog(self.window,SVGDocument(Path(path)),self.on_open,self.chatgpt_session,self.subscription_model.get())
        except Exception as exc:messagebox.showerror("无法打开",str(exc)[:400],parent=self.window)
    def complex_workbench(self):
        from .complex_dialog import ComplexDialog
        ComplexDialog(self.window,self.on_open,self.chatgpt_session,self.subscription_model.get(),self.current)
    def visual_asset_review(self):
        from tkinter import simpledialog
        from .ai_asset_first import QUERIES
        from .siwc_asset_review import shortlist,recommend,contact_sheet,apply_choice
        from .ai_patch import revision
        from PIL import ImageTk
        try:
            scene=self.current()
            options=[n for n in scene["nodes"] if n["kind"]=="asset" or (n["kind"] in QUERIES and not n.get("params"))]
            if not options:raise ValueError("当前场景没有可替换的插图节点")
            node_id=simpledialog.askstring("视觉筛选","请选择节点 ID：\n"+"\n".join(n["id"]+" · "+n["label"] for n in options),parent=self.window)
            if node_id is None:return
            node=next((n for n in options if n["id"]==node_id),None)
            if node is None:raise ValueError("节点不存在")
            query=simpledialog.askstring("素材检索","输入精确生物学对象及所需形态、视角",initialvalue=node.get("asset_query") or QUERIES.get(node["kind"],node["label"]),parent=self.window)
            if not query:return
            session=self.chatgpt_session;model=self.subscription_model.get()
            use_ai=session is not None and messagebox.askyesno("ChatGPT 视觉筛选","是否发送候选缩略图和检索词到官方推理接口？选择否仅在本地手工选择。",parent=self.window)
            def job():
                lib=Library();rows=shortlist(lib,query)
                if not rows:raise ValueError("未找到可验证本地 SVG；先从目录导入候选，不自动生图")
                choice=recommend(query,rows,session,model,consent=True) if use_ai else {"choice":0,"reason":"本地手工选择","asset_id":None}
                return rows,choice,contact_sheet(rows)
            def done(result):
                rows,choice,sheet=result
                w=tk.Toplevel(self.window);w.title("候选素材审阅");w.transient(self.window);w.geometry("980x790")
                sheet.thumbnail((940,610));photo=ImageTk.PhotoImage(sheet,master=w)
                image_label=ttk.Label(w,image=photo);image_label.image=photo;image_label.pack()
                ttk.Label(w,text="AI 推荐编号："+str(choice["choice"])+"；"+choice["reason"],wraplength=900).pack(pady=4)
                ttk.Label(w,text="\n".join(str(r["slot"])+" · "+r["name"] for r in rows),wraplength=900).pack()
                var=tk.StringVar(w,str(choice["choice"]) if choice["choice"] else "")
                ttk.Combobox(w,textvariable=var,values=[str(r["slot"]) for r in rows],state="readonly").pack(pady=4)
                def select():
                    try:
                        if revision(self.current())!=revision(scene):raise ValueError("场景已修改，请重新筛选")
                        row=next(r for r in rows if str(r["slot"])==var.get())
                        if not messagebox.askyesno("确认素材","已核对所选素材的生物学身份和使用权利？",parent=w):return
                        revised=apply_choice(scene,node_id,Library(),rows,{"asset_id":row["asset_id"]},base_revision=revision(scene),confirmed=True)
                        self.display(revised);w.destroy()
                    except Exception as exc:messagebox.showerror("未替换",str(exc),parent=w)
                ttk.Button(w,text="确认并替换节点",command=select).pack(pady=4)
            self.start(job,done)
        except Exception as exc:messagebox.showerror("未筛选",str(exc),parent=self.window)
    def resume_manual_batch(self):
        from .chatgpt_artwork_batch import resume_pending,instructions
        try:
            manifest=resume_pending(Library())
            self.show_batch_prompt(instructions(manifest))
        except Exception as exc:messagebox.showerror("未恢复",str(exc),parent=self.window)
    def show_batch_prompt(self,prompt):
        w=tk.Toplevel(self.window);w.title("ChatGPT 网页手动素材批次");w.geometry("800x550")
        t=tk.Text(w,wrap="word");t.pack(fill="both",expand=True);t.insert("1.0",prompt)
        def copy():
            w.clipboard_clear();w.clipboard_append(prompt)
        ttk.Button(w,text="复制提示词",command=copy).pack(pady=4)
    def open_vault(self):
        from .generated_ui import VaultDialog
        VaultDialog(self.window)
    def chatgpt_batch(self):
        try:
            from .chatgpt_artwork_batch import batch,instructions
            scene=self.current()
            def job():
                _,manifest=batch(scene,Library())
                return instructions(manifest)
            self.start(job,self.show_batch_prompt)
        except Exception as exc:messagebox.showerror("未生成批次",str(exc),parent=self.window)
    def preview_assets(self):
        try:
            from .ai_asset_first import plan
            scene=self.current();download=self.catalog_download.get()
            self.start(lambda:plan(scene,Library(),download=download),self.show_asset_plan)
        except Exception as exc:messagebox.showerror("素材预检失败",str(exc),parent=self.window)
    def show_asset_plan(self,result):
        import json
        scene,report=result
        self.display(scene)
        self.show_retrieval(report)
    def show_retrieval(self,report):
        import json
        w=tk.Toplevel(self.window);w.title("素材检索及回退记录");w.geometry("850x550")
        text=tk.Text(w,wrap="word");text.pack(fill="both",expand=True)
        text.insert("1.0",json.dumps(report,ensure_ascii=False,indent=2));text.configure(state="disabled")
    def render(self):
        try:
            if not self.review.get():raise ValueError("请先核对场景")
            scene=self.current()
            asset_first,download=self.asset_first.get(),self.catalog_download.get()
            def job():
                lib=Library()
                prepared=scene;retrieval=None
                if asset_first:
                    from .ai_asset_first import plan
                    prepared,retrieval=plan(scene,lib,download=download)
                doc,report=build(prepared,lib)
                if retrieval is not None:report["asset_retrieval"]=retrieval
                return doc,report
            self.start(job,self.open_result)
        except Exception as exc:messagebox.showerror("未生成",str(exc),parent=self.window)
    def open_result(self,result):
        doc,report=result
        if "asset_retrieval" in report:self.show_retrieval(report["asset_retrieval"])
        self.status.set("生成成功；布局提示 "+str(len(report["warnings"]))+" 项，仍需人工核对。")
        if report["warnings"]:
            messagebox.showwarning("布局提示","；".join(str(x) for x in report["warnings"][:8]),parent=self.window)
        self.on_open(doc)
    def start(self,job,done):
        if self.future is not None:raise ValueError("已有任务在运行")
        self.future=self.pool.submit(job);self.done=done
        for widget in self.controls:widget.configure(state="disabled")
        self.description.configure(state="disabled");self.scene.configure(state="disabled")
        self.status.set("正在执行所选任务…")
        self.timer=self.window.after(100,self.poll)
    def poll(self):
        self.timer=None
        if not self.future.done():self.timer=self.window.after(100,self.poll);return
        future,self.future=self.future,None
        for widget in self.controls:widget.configure(state="readonly" if isinstance(widget,ttk.Combobox) else "normal")
        self.description.configure(state="normal");self.scene.configure(state="normal")
        try:self.done(future.result())
        except Exception as exc:self.status.set("任务未完成");messagebox.showerror("未完成",str(exc)[:400],parent=self.window)
    def close(self):
        if self.future is not None and not self.future.done():
            messagebox.showinfo("任务运行中","当前请求结束后再关闭窗口。",parent=self.window);return False
        if self.timer is not None:self.window.after_cancel(self.timer)
        self.pool.shutdown(wait=False,cancel_futures=True);self.window.destroy()
        if self.bound_workspace is not None:self.bound_workspace.cleanup();self.bound_workspace=None
        return True
