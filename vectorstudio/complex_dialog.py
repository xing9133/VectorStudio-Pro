"""Review complex composition JSON, then render using native SVG editor."""
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .complex_scene import loads,dumps
from .complex_examples import example
from .complex_layout import build
from .asset_library import Library
from .ai_asset_first import plan
class ComplexDialog:
    def __init__(self,parent,on_open,session,model,scene_getter=None):
        self.on_open=on_open;self.session=session;self.model=model;self.scene_getter=scene_getter
        self.pool=ThreadPoolExecutor(max_workers=1);self.future=None;self.timer=None
        self.window=w=tk.Toplevel(parent);w.title("复杂科研场景工作台");w.geometry("1000x760")
        w.protocol("WM_DELETE_WINDOW",self.close)
        p=ttk.Frame(w,padding=10);p.pack(fill="both",expand=True)
        self.controls=[];bar=ttk.Frame(p);bar.pack(fill="x")
        for name,fn in (("复杂示例",lambda:self.display(example())),("加载 JSON",self.load),("另存 JSON",self.save),("ChatGPT 多区室构图",self.propose),("生成 SVG 并编辑",self.render)):
            b=ttk.Button(bar,text=name,command=fn);b.pack(side="left",padx=3);self.controls.append(b)
        self.asset_first=tk.BooleanVar(w,True)
        ttk.Checkbutton(p,text="优先复用本地已验证 SVG（不自动下载或生图）",variable=self.asset_first).pack(anchor="w")
        self.review=tk.BooleanVar(w,False)
        ttk.Checkbutton(p,text="已审阅对象、区室位置、关系和素材权限",variable=self.review).pack(anchor="w")
        self.body=tk.Text(p,wrap="none");self.body.pack(fill="both",expand=True)
        self.body.bind("<<Modified>>",self.changed)
        self.status=tk.StringVar(w,"先加载复杂场景、示例或从已有场景生成构图提案。")
        ttk.Label(p,textvariable=self.status,wraplength=950).pack(anchor="w")
    def changed(self,_=None):
        if self.body.edit_modified():self.review.set(False);self.body.edit_modified(False)
    def display(self,spec):
        self.body.delete("1.0","end");self.body.insert("1.0",dumps(spec));self.review.set(False)
    def current(self):return loads(self.body.get("1.0","end").strip())
    def error(self,e):messagebox.showerror("未完成",str(e)[:500],parent=self.window)
    def load(self):
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("Composition JSON","*.json")])
        if path:
            try:
                with Path(path).open("rb") as f:self.display(loads(f.read(256*1024+1)))
            except Exception as e:self.error(e)
    def save(self):
        try:
            spec=self.current();path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".json")
            if path:
                with Path(path).open("x",encoding="utf-8") as f:f.write(dumps(spec))
        except Exception as e:self.error(e)
    def propose(self):
        try:
            if self.session is None or not self.scene_getter:raise ValueError("请在 AI 工作台先登录并准备科研场景")
            scene=self.scene_getter()
            if not messagebox.askyesno("订阅构图","发送当前科研场景文字及关系至官方推理接口？不上传本地素材或文件。",parent=self.window):return
            from .siwc_complex import propose
            self.start(lambda:propose(scene,self.session,self.model,consent=True),self.display)
        except Exception as e:self.error(e)
    def render(self):
        try:
            if not self.review.get():raise ValueError("请先审阅复杂场景")
            spec=self.current();asset_first=self.asset_first.get()
            def job():
                lib=Library()
                if asset_first:
                    scene,retrieval=plan(spec["scene"],lib)
                    prepared={**spec,"scene":scene}
                else:prepared=spec
                return build(prepared,lib)
            def done(result):
                doc,report=result
                if report["warnings"]:
                    messagebox.showwarning("构图诊断","；".join(str(w) for w in report["warnings"][:12]),parent=self.window)
                self.on_open(doc)
                self.status.set(f"已生成 {len(report['nodes'])} 个节点；未解决问题 {len(report['warnings'])} 项。")
            self.start(job,done)
        except Exception as e:self.error(e)
    def start(self,job,done):
        if self.future is not None:raise ValueError("已有任务")
        self.future=self.pool.submit(job);self.done=done
        for b in self.controls:b.configure(state="disabled")
        self.body.configure(state="disabled");self.timer=self.window.after(100,self.poll)
    def poll(self):
        self.timer=None
        if not self.future.done():self.timer=self.window.after(100,self.poll);return
        future,self.future=self.future,None
        for b in self.controls:b.configure(state="normal")
        self.body.configure(state="normal")
        try:self.done(future.result())
        except Exception as e:self.error(e)
    def close(self):
        if self.future is not None:return
        self.pool.shutdown(wait=False,cancel_futures=True);self.window.destroy()
