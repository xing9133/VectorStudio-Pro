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
    def __init__(self,parent,on_open):
        self.on_open=on_open;self.parent=parent;self.pool=ThreadPoolExecutor(max_workers=1);self.future=None;self.timer=None
        self.window=w=tk.Toplevel(parent);w.title("AI 科研绘图 · 审阅后生成");w.geometry("980x760");w.transient(parent)
        w.protocol("WM_DELETE_WINDOW",self.close)
        p=ttk.Frame(w,padding=10);p.pack(fill="both",expand=True)
        self.mode=tk.StringVar(w,"mechanism");self.title=tk.StringVar(w,"Scientific illustration")
        self.provider=tk.StringVar(w,"openai");self.model=tk.StringVar(w,"");self.endpoint=tk.StringVar(w,"");self.key_env=tk.StringVar(w,"")
        self.status=tk.StringVar(w,"离线输入明确关系，或使用模型生成待审阅 JSON。不会自动发送本地文件。")
        self.consent=tk.BooleanVar(w,False);self.review=tk.BooleanVar(w,False)
        self.controls=[]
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
        ttk.Label(p,text="待审阅场景（可手工修改 JSON；科研关系与素材授权须自行核对）").pack(anchor="w",pady=4)
        self.scene=tk.Text(p,height=15,wrap="none");self.scene.pack(fill="both",expand=True)
        self.scene.bind("<<Modified>>",self.modified)
        ttk.Checkbutton(p,text="我已核对绘图关系与场景内容，理解这不是实验结果。",variable=self.review).pack(anchor="w")
        btn=ttk.Button(p,text="生成并打开可编辑矢量图",command=self.render);btn.pack(anchor="e",pady=5);self.controls.append(btn)
        ttk.Label(p,textvariable=self.status,wraplength=920).pack(anchor="w")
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
    def render(self):
        try:
            if not self.review.get():raise ValueError("请先核对场景")
            scene=self.current()
            self.start(lambda:build(scene,Library() if any(n["kind"]=="asset" for n in scene["nodes"]) else None),self.open_result)
        except Exception as exc:messagebox.showerror("未生成",str(exc),parent=self.window)
    def open_result(self,result):
        doc,report=result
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
        self.pool.shutdown(wait=False,cancel_futures=True);self.window.destroy();return True
