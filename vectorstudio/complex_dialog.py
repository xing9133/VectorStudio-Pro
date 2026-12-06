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
        for name,fn in (("复杂示例",lambda:self.display(example())),("加载 JSON",self.load),("另存 JSON",self.save),("ChatGPT 多区室构图",self.propose),("参考图引导",self.reference_propose),("成图质量诊断",self.diagnose),("ChatGPT 反馈优化",self.optimize),("生成 SVG 并编辑",self.render)):
            b=ttk.Button(bar,text=name,command=fn);b.pack(side="left",padx=3);self.controls.append(b)
        self.asset_first=tk.BooleanVar(w,True)
        ttk.Checkbutton(p,text="优先复用本地已验证 SVG（不自动下载或生图）",variable=self.asset_first).pack(anchor="w")
        qualitybar=ttk.Frame(p);qualitybar.pack(fill="x",pady=3)
        self.print_width=tk.StringVar(w,"180");self.rounds=tk.StringVar(w,"2")
        ttk.Label(qualitybar,text="目标印刷宽度 mm").pack(side="left")
        ttk.Entry(qualitybar,textvariable=self.print_width,width=7).pack(side="left",padx=4)
        ttk.Label(qualitybar,text="反馈轮次（1–3）").pack(side="left")
        ttk.Combobox(qualitybar,textvariable=self.rounds,values=("1","2","3"),state="readonly",width=4).pack(side="left",padx=4)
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
    def reference_propose(self):
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("Reference images","*.png *.jpg *.jpeg *.webp")])
        if path:self.propose(reference=path)
    def propose(self,reference=None):
        try:
            if self.session is None or not self.scene_getter:raise ValueError("请在 AI 工作台先登录并准备科研场景")
            scene=self.scene_getter()
            message="发送当前科研场景文字及关系至官方推理接口？不上传本地素材库。"
            if reference:message="发送所选参考图及当前科研场景至官方推理接口？参考图仅用于视觉构图，不嵌入 SVG。"
            if not messagebox.askyesno("订阅构图",message,parent=self.window):return
            from .siwc_complex import propose
            self.start(lambda:propose(scene,self.session,self.model,consent=True,reference=reference),self.display)
        except Exception as e:self.error(e)
    def show_quality(self,report):
        import json
        w=tk.Toplevel(self.window);w.title("科研成图质量诊断");w.geometry("880x620")
        t=tk.Text(w,wrap="word");t.pack(fill="both",expand=True)
        t.insert("1.0",json.dumps(report,ensure_ascii=False,indent=2));t.configure(state="disabled")
    def prepare(self,spec,lib,asset_first):
        if not asset_first:return spec
        scene,_=plan(spec["scene"],lib)
        return {**spec,"scene":scene}
    def diagnose(self):
        try:
            from .composition_quality import audit
            spec=self.current();width=float(self.print_width.get());asset_first=self.asset_first.get()
            def job():
                lib=Library();prepared=self.prepare(spec,lib,asset_first)
                doc,report=build(prepared,lib)
                return audit(prepared,doc,report,print_width_mm=width)
            self.start(job,self.show_quality)
        except Exception as e:self.error(e)
    def optimize(self):
        try:
            if self.session is None:raise ValueError("请先登录 ChatGPT 并选择授权模型")
            if not self.review.get():raise ValueError("请先审核场景及素材")
            spec=self.current();width=float(self.print_width.get());rounds=int(self.rounds.get());asset_first=self.asset_first.get()
            if not 1<=rounds<=3:raise ValueError("反馈轮次必须为1–3")
            if not messagebox.askyesno("视觉反馈授权",f"最多 {rounds} 次向官方推理接口发送当前成图预览和构图参数，可能消耗订阅额度。不会调用付费 API。确认？",parent=self.window):return
            from .composition_feedback import optimize,propose
            def job():
                lib=Library();prepared=self.prepare(spec,lib,asset_first)
                return optimize(prepared,lib,lambda s,p,q:propose(s,p,q,self.session,self.model,consent=True),rounds=rounds,print_width_mm=width)
            def done(result):
                revised,doc,report=result
                self.show_quality({"final":report["quality"],"history":report["revision_history"]})
                if not any(r["accepted"] for r in report["revision_history"][1:]):
                    self.status.set("没有通过本地质量门槛的优化；保留原始场景。");return
                # Only replace the JSON draft after an explicit local review;
                # do not overwrite saved JSON or any manually edited SVG.
                if messagebox.askyesno("采用候选构图","检测到局部指标改善。是否将较优构图载入待审阅区？原文件不变。",parent=self.window):
                    self.display(revised)
                    self.status.set("候选已载入，请重新核对后生成 SVG。")
            self.start(job,done)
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
