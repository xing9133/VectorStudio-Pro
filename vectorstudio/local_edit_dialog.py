"""Desktop local-edit preview for existing static SVGs; explicit user scope."""
import tkinter as tk
from tkinter import ttk,messagebox,filedialog,simpledialog
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
from PIL import ImageTk
from .svg_document import SVGDocument,tag,white
from .local_svg_patch import scope,plan,apply,parse

class LocalEditDialog:
    def __init__(self,parent,doc,on_open,session=None,model=""):
        self.doc=doc;self.on_open=on_open;self.session=session;self.model=model
        self.pool=ThreadPoolExecutor(max_workers=1);self.future=None;self.proposal=None
        self.w=w=tk.Toplevel(parent);w.title("SVG 局部精修 · 原图保护");w.geometry("1080x780")
        w.protocol("WM_DELETE_WINDOW",self.close)
        frame=ttk.Frame(w,padding=8);frame.pack(fill="both",expand=True)
        top=ttk.Frame(frame);top.pack(fill="both",expand=True)
        left=ttk.Frame(top);left.pack(side="left",fill="both")
        ttk.Label(left,text="选择可编辑对象（最多12个）").pack(anchor="w")
        self.keys=list(doc.nodes)
        self.objects=tk.Listbox(left,selectmode="extended",exportselection=False,width=46,height=18)
        scroll=ttk.Scrollbar(left,command=self.objects.yview);self.objects.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");self.objects.pack(side="left",fill="both",expand=True)
        for key in self.keys:
            node=doc.nodes[key];label=(" "+"".join(node.itertext())[:36]) if tag(node)=="text" else ""
            self.objects.insert("end",key+" · "+tag(node)+label)
        self.preview=ttk.Label(top);self.preview.pack(side="left",fill="both",expand=True,padx=8)
        self.show(doc.preview())
        self.objects.bind("<<ListboxSelect>>",self.invalidate)
        form=ttk.Frame(frame);form.pack(fill="x",pady=4)
        self.pad=tk.StringVar(w,"16");self.label=tk.StringVar(w,"")
        ttk.Label(form,text="允许边界扩展(px)").pack(side="left");ttk.Entry(form,textvariable=self.pad,width=6).pack(side="left")
        ttk.Label(form,text="明确授权新文字（仅单选普通文本）").pack(side="left",padx=6);ttk.Entry(form,textvariable=self.label,width=30).pack(side="left",fill="x",expand=True)
        self.pad.trace_add("write",self.invalidate);self.label.trace_add("write",self.invalidate)
        ttk.Label(frame,text="修改要求（仅选定对象的颜色、线宽、字号、字体、有限移动；文字必须明确授权）").pack(anchor="w")
        self.instructions=tk.Text(frame,height=3,wrap="word");self.instructions.pack(fill="x")
        bar=ttk.Frame(frame);bar.pack(fill="x",pady=4)
        self.buttons=[]
        for title,fn in (("本地文字替换",self.local_text),("ChatGPT 视觉提案",self.remote),("语义组合",self.group),("原图局部重建",self.repair),("查看原图",lambda:self.show(self.doc.preview())),("查看候选",self.show_candidate),("确认应用",self.accept),("保存对比版本",self.bundle),("另存 SVG",self.save)):
            b=ttk.Button(bar,text=title,command=fn);b.pack(side="left",padx=3);self.buttons.append(b)
        self.status=tk.StringVar(w,"原始文件不会覆盖。未选区域像素必须保持完全一致。")
        ttk.Label(frame,textvariable=self.status,wraplength=1000).pack(anchor="w")
    def show(self,im):
        im=white(im);im.thumbnail((690,420));self.photo=ImageTk.PhotoImage(im,master=self.w);self.preview.configure(image=self.photo)
    def invalidate(self,*_):
        self.proposal=None
        if hasattr(self,"status"):self.status.set("选择已变更，请重新生成候选。")
    def selection(self):
        keys=[self.keys[i] for i in self.objects.curselection()]
        text=self.label.get().strip()
        if text and len(keys)!=1:raise ValueError("替换文字时仅选择一个普通文本")
        return scope(self.doc,keys,padding=float(self.pad.get()),labels={keys[0]:text} if text else {})
    def local_text(self):
        try:
            a=self.selection()
            if not a["approved_labels"]:raise ValueError("请输入明确的新文字")
            ops=[{"op":"text","id":k,"value":v} for k,v in a["approved_labels"].items()]
            self.ready(plan(self.doc,a,{"base_revision":a["base_revision"],"operations":ops}))
        except Exception as e:self.error(e)
    def group(self):
        try:
            from .reference_repair import semantic_group
            keys=[self.keys[i] for i in self.objects.curselection()]
            self.ready(semantic_group(self.doc,keys))
        except Exception as e:self.error(e)
    def repair(self):
        try:
            keys=[self.keys[i] for i in self.objects.curselection()]
            if len(keys)!=1 or self.label.get().strip():raise ValueError("选择一个独立无文字对象或已组合的图形")
            path=filedialog.askopenfilename(parent=self.w,filetypes=[("Original reference","*.png *.jpg *.jpeg")])
            if not path:return
            choice=messagebox.askyesnocancel("局部重建引擎","是：本地复刻 + Codex 精修；否：仅离线高保真复刻；取消：不执行。",parent=self.w)
            if choice is None:return
            if not messagebox.askyesno("核对裁剪区域","原图和SVG必须是相同像素画布，且目标区域无文字、无其他重叠科研对象。请确认。",parent=self.w):return
            binary=None
            if choice:
                binary=simpledialog.askstring("Codex CLI","本地已登录 Codex 原生程序路径，留空自动寻找",parent=self.w)
                if binary is None:return
                if not messagebox.askyesno("发送授权","只向本地 Codex 账户提交原图裁剪区域及其复刻草稿，可能消耗账户额度。确认？",parent=self.w):return
            from .reference_repair import repair
            a=self.selection();self.pending_scope=a;self.proposal=None
            self.future=self.pool.submit(repair,self.doc,keys[0],path,padding=a["padding"],provider="codex" if choice else "offline",binary=binary or None,consent=bool(choice))
            for b in self.buttons:b.configure(state="disabled")
            self.objects.configure(state="disabled");self.w.after(100,self.poll)
        except Exception as e:self.error(e)
    def remote(self):
        try:
            if self.session is None:raise ValueError("先在 AI 工作台登录 ChatGPT 并选择模型")
            a=self.selection();instruction=self.instructions.get("1.0","end").strip()
            if not messagebox.askyesno("发送授权","将当前整图预览及选中对象信息发往官方 ChatGPT 接口；可能消耗账户额度。确认资料可发送？",parent=self.w):return
            from .siwc_svg_edit import propose
            self.proposal=None
            self.pending_scope=a
            self.future=self.pool.submit(propose,self.doc,a,instruction,self.session,self.model,consent=True)
            for b in self.buttons:b.configure(state="disabled")
            self.objects.configure(state="disabled")
            self.w.after(100,self.poll)
        except Exception as e:self.error(e)
    def poll(self):
        if not self.future.done():self.w.after(100,self.poll);return
        f,self.future=self.future,None
        for b in self.buttons:b.configure(state="normal")
        self.objects.configure(state="normal")
        try:
            result=f.result()
            proposal=result[1] if isinstance(result,tuple) else result
            if self.selection()!=self.pending_scope:raise ValueError("授权范围已改变，请重新生成候选")
            self.ready(proposal)
        except Exception as e:self.error(e)
    def ready(self,proposal):
        self.proposal=proposal;self.show(proposal["after"])
        report=proposal["report"]
        if report.get("mode")=="semantic_group":self.status.set("组合前后像素完全一致；保留所有子对象ID。")
        elif "local_before" in report:self.status.set(f"局部SSIM {report['local_before']['ssim']:.5f} → {report['local_after']['ssim']:.5f}；区域外像素完全一致。")
        else:self.status.set("候选通过局部保护检查；可切换原图/候选。实际变化像素框："+str(report["changed_pixel_box"]))
    def show_candidate(self):
        if self.proposal:self.show(self.proposal["after"])
    def accept(self):
        try:
            if not self.proposal:raise ValueError("尚无候选")
            if not messagebox.askyesno("确认局部精修","请核对科学含义及视觉效果。确认应用到当前副本？",parent=self.w):return
            apply(self.doc,self.proposal,confirmed=True);self.proposal=None;self.show(self.doc.preview());self.on_open(self.doc)
            self.keys=list(self.doc.nodes);self.objects.delete(0,"end")
            for key in self.keys:
                node=self.doc.nodes[key];label=(" "+"".join(node.itertext())[:36]) if tag(node)=="text" else ""
                self.objects.insert("end",key+" · "+tag(node)+label)
            self.status.set("已应用，可在原生编辑器撤销。若改了科学标签，原场景 JSON 需要另行同步。")
        except Exception as e:self.error(e)
    def bundle(self):
        try:
            from .reference_repair import save_bundle
            if not self.proposal:raise ValueError("先生成候选")
            parent=filedialog.askdirectory(parent=self.w,title="选择版本保存位置")
            if not parent:return
            name=simpledialog.askstring("版本目录","新目录名称（不可覆盖）",initialvalue="local-repair",parent=self.w)
            if not name:return
            if Path(name).name!=name or name in (".",".."):raise ValueError("输入单一目录名")
            save_bundle(self.doc,self.proposal,Path(parent)/name)
            self.status.set("原版及候选 SVG、预览和诊断报告均已保存。")
        except Exception as e:self.error(e)
    def save(self):
        try:
            p=filedialog.asksaveasfilename(parent=self.w,defaultextension=".svg",filetypes=[("SVG","*.svg")])
            if p:
                if Path(p).exists() or Path(p).is_symlink():raise ValueError("请选择新文件，不覆盖原图")
                self.doc.export(Path(p));self.status.set("已另存。")
        except Exception as e:self.error(e)
    def error(self,e):messagebox.showerror("局部修改未完成",str(e)[:500],parent=self.w)
    def close(self):
        if self.future:return
        self.pool.shutdown(wait=False,cancel_futures=True);self.w.destroy()
