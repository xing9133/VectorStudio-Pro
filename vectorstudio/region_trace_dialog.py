"""Select a source region before any whole-image vectorization."""
from concurrent.futures import ThreadPoolExecutor
from math import floor,ceil
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageTk
from .region_first import validate_box,trace_region,save_result
from .svg_document import SVGDocument,white

class RegionTraceDialog:
    def __init__(self,parent,image,runtime,on_open,*,on_replace=None,on_add=None,on_assemble=None,initial_box=None):
        self.image=image.copy();self.runtime=runtime;self.on_open=on_open;self.on_replace=on_replace;self.on_add=on_add;self.on_assemble=on_assemble
        self.pool=ThreadPoolExecutor(max_workers=1);self.future=None;self.timer=None
        self.box=None;self.points=None;self.mask=None;self.candidates=[];self.result=None;self.mapping=None;self.drag=None;self.task=None;self.sam_options=None
        from .sam_session import SamSession
        self.sam_session=SamSession()
        self.previous=parent.grab_current()
        self.window=w=tk.Toplevel(parent);w.title("区域优先复刻 · Cell Precision 64");w.geometry("1050x650");w.minsize(800,480);w.transient(parent)
        w.protocol("WM_DELETE_WINDOW",self.close)
        ttk.Label(w,text="在原始图上拖动框选 → 可选套索精确轮廓 → 局部复刻 → 核对后导出。无需先复刻整图。",padding=10,wraplength=950).pack(fill="x")
        body=ttk.Frame(w,padding=8);body.pack(fill="both",expand=True)
        self.canvas=tk.Canvas(body,bg="#e8edf1",highlightthickness=0)
        self.canvas.pack(side="left",fill="both",expand=True,padx=4)
        self.canvas.bind("<Configure>",lambda _:self.draw())
        self.canvas.bind("<Button-1>",self.start_box);self.canvas.bind("<B1-Motion>",self.drag_box);self.canvas.bind("<ButtonRelease-1>",self.end_box)
        right=ttk.Frame(body);right.pack(side="right",fill="both",expand=True,padx=4)
        ttk.Label(right,text="独立 SVG 实际渲染（棋盘格表示透明）").pack()
        self.preview=ttk.Label(right);self.preview.pack(fill="both",expand=True)
        bar=ttk.Frame(w,padding=8);bar.pack(fill="x")
        self.lasso=ttk.Button(bar,text="精确轮廓套索…",command=self.pick,state="disabled");self.lasso.pack(side="left",padx=3)
        self.sam=ttk.Button(bar,text="SAM 智能抠图…",command=self.segment,state="disabled");self.sam.pack(side="left",padx=3)
        self.brush=ttk.Button(bar,text="前景/背景笔刷…",command=self.paint_mask,state="disabled");self.brush.pack(side="left",padx=3)
        self.trace=ttk.Button(bar,text="局部 Cell64 复刻",command=self.run,state="disabled");self.trace.pack(side="left",padx=3)
        self.save=ttk.Button(bar,text="导出独立 SVG…",command=self.export,state="disabled");self.save.pack(side="right",padx=3)
        self.edit=ttk.Button(bar,text="进入独立对象编辑",command=self.open_editor,state="disabled")
        if on_open is not None:self.edit.pack(side="right",padx=3)
        self.replace_button=None
        if on_replace is not None:
            self.replace_button=ttk.Button(bar,text="原位替换…",command=self.replace,state="disabled");self.replace_button.pack(side="right",padx=3)
        self.add_button=None;self.assembly_button=None
        if on_add is not None:
            self.add_button=ttk.Button(bar,text="追加到画布并继续",command=self.append_result,state="disabled");self.add_button.pack(side="right",padx=3)
        if on_assemble is not None:
            self.assembly_button=ttk.Button(w,text="开始连续组装（原图坐标）",command=self.assemble);self.assembly_button.pack(anchor="w",padx=12)
        self.review=tk.BooleanVar(w,False)
        self.review_button=ttk.Checkbutton(w,text="已核对边界及外观（框选本身不保证语义完整）",variable=self.review,command=self.refresh,state="disabled");self.review_button.pack(anchor="w",padx=12)
        self.status=tk.StringVar(w,"请在左侧框选对象。矩形模式保留框内背景，套索模式仅保留选区。")
        ttk.Label(w,textvariable=self.status,wraplength=950,padding=8).pack(fill="x")
        if initial_box is not None:self.box=validate_box(self.image,tuple(initial_box));self.refresh()
        w.grab_set()

    def draw(self):
        cv=self.canvas;cv.delete("all")
        im=white(self.image);im.thumbnail((max(1,cv.winfo_width()-12),max(1,cv.winfo_height()-12)),Image.Resampling.LANCZOS)
        x=(cv.winfo_width()-im.width)//2;y=(cv.winfo_height()-im.height)//2
        self.photo=ImageTk.PhotoImage(im,master=self.window);cv.create_image(x,y,image=self.photo,anchor="nw")
        sx=im.width/self.image.width;sy=im.height/self.image.height;self.mapping=(x,y,sx,sy)
        if self.box:
            a,b,A,B=self.box;cv.create_rectangle(x+a*sx,y+b*sy,x+A*sx,y+B*sy,outline="#3478c7",width=2,tags="selection")
        if self.points:
            pts=[(x+a*sx,y+b*sy) for a,b in self.points]
            cv.create_line(*[v for p in pts+[pts[0]] for v in p],fill="#ee8b20",width=2,tags="selection")

    def invalidate(self):
        self.result=None;self.review.set(False);self.preview.configure(image="");self.preview_photo=None;self.refresh()

    def refresh(self):
        idle=self.future is None
        for btn in (self.trace,self.lasso,self.sam,self.brush):btn.configure(state="normal" if idle and self.box else "disabled")
        self.review_button.configure(state="normal" if idle and self.result else "disabled")
        if self.assembly_button is not None:self.assembly_button.configure(state='normal' if idle else 'disabled')
        for btn in (self.save,self.edit,self.replace_button,self.add_button):
            if btn is not None:btn.configure(state="normal" if idle and self.result and self.review.get() else "disabled")

    def start_box(self,e):
        if self.future is None and self.mapping:
            x,y,sx,sy=self.mapping
            if x<=e.x<=x+sx*self.image.width and y<=e.y<=y+sy*self.image.height:self.drag=(e.x,e.y,self.mapping)
    def drag_box(self,e):
        if self.drag:
            x,y,_=self.drag;self.canvas.delete("drag");self.canvas.create_rectangle(x,y,e.x,e.y,outline="#3478c7",width=2,tags="drag")
    def end_box(self,e):
        if not self.drag:return
        a,b,m=self.drag;self.drag=None;self.canvas.delete("drag")
        if m!=self.mapping:return
        x,y,sx,sy=m
        box=(max(0,floor((min(a,e.x)-x)/sx)),max(0,floor((min(b,e.y)-y)/sy)),min(self.image.width,ceil((max(a,e.x)-x)/sx)),min(self.image.height,ceil((max(b,e.y)-y)/sy)))
        try:self.box=validate_box(self.image,box)
        except ValueError as exc:self.status.set(str(exc));return
        self.points=None;self.mask=None;self.candidates=[];self.invalidate();self.draw();self.status.set("已框选。可直接复刻矩形，或进一步套索去除框内背景。")
    def pick(self):
        if self.future or not self.box:return
        from .mask_picker import PolygonPicker
        def chosen(pts):
            self.points=pts;self.mask=None;self.candidates=[];self.invalidate();self.draw();self.status.set("已选轮廓，请局部复刻。")
        PolygonPicker(self.window,self.image,self.box,chosen)
    def segment(self):
        if self.future or not self.box:return
        from .semantic_masks import CONFIGS
        from .region_mask import predict_box
        from tkinter import simpledialog
        if self.sam_options is None:
            checkpoint=filedialog.askopenfilename(parent=self.window,title="选择本机可信 SAM 2.1 权重",filetypes=[("PyTorch checkpoint","*.pt")])
            if not checkpoint:return
            model=simpledialog.askinteger("SAM 2.1 模型","1=Tiny, 2=Small, 3=Base+, 4=Large",parent=self.window,minvalue=1,maxvalue=4,initialvalue=1)
            if model is None:return
            device="cuda" if messagebox.askyesno("运行设备","使用 CUDA GPU？选择否则使用 CPU。",parent=self.window) else "cpu"
            self.sam_options=(checkpoint,CONFIGS[model-1],device)
        opts=self.sam_options;box=self.box
        self.invalidate();self.task="sam"
        def work():
            import torch
            with torch.inference_mode():
                return self.sam_session.run(*opts,lambda predictor:predict_box(self.image,box,predictor))
        self.future=self.pool.submit(work);self.refresh()
        self.status.set("正在本机 SAM 分割，不上传图片。");self.timer=self.window.after(80,self.poll)
    def show_mask(self):
        from .region_mask import overlay
        im=overlay(self.image.crop(self.box),self.mask);im.thumbnail((430,420),Image.Resampling.LANCZOS)
        self.preview_photo=ImageTk.PhotoImage(im,master=self.window);self.preview.configure(image=self.preview_photo)
    def choose_candidates(self,rows):
        from .region_mask import overlay
        dlg=tk.Toplevel(self.window);dlg.title("选择 SAM 候选轮廓");dlg.transient(self.window)
        ttk.Label(dlg,text="绿色是保留区域。模型分数不是识别准确率；边缘截断时应扩大框选。",padding=8,wraplength=800).pack()
        bar=ttk.Frame(dlg);bar.pack(padx=8,pady=6);photos=[]
        def close():
            dlg.destroy();self.window.grab_set()
        def choose(row):
            close();self.mask=row["mask"].copy();self.points=None;self.invalidate();self.draw();self.show_mask()
            self.status.set("已选择 SAM 掩膜；可用前景/背景笔刷修正，再局部复刻。")
        for i,row in enumerate(rows):
            im=overlay(self.image.crop(self.box),row["mask"]);im.thumbnail((250,270),Image.Resampling.LANCZOS)
            ph=ImageTk.PhotoImage(im,master=dlg);photos.append(ph)
            frame=ttk.Frame(bar,padding=4);frame.pack(side="left")
            ttk.Label(frame,image=ph).pack()
            ttk.Label(frame,text=f"候选 {i+1} · 分数 {row['model_score']:.3f}\\n框外截去 {row['clipped_pixels']} 像素"+(" · 接触框边" if row["touches_box_edge"] else ""),wraplength=250).pack()
            ttk.Button(frame,text="采用此轮廓",command=lambda r=row:choose(r)).pack(pady=4)
        dlg.photos=photos;dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()
    def paint_mask(self):
        if self.future or not self.box:return
        from .region_first import prepare_crop
        from .mask_brush_dialog import MaskBrush
        try:_,_,mask,_=prepare_crop(self.image,self.box,points=self.points,mask=self.mask)
        except ValueError as exc:self.status.set(str(exc));return
        def chosen(m):
            self.mask=m;self.points=None;self.candidates=[];self.invalidate();self.draw();self.show_mask()
            self.status.set("掩膜已修正；请重新局部复刻。")
        MaskBrush(self.window,self.image.crop(self.box),mask,chosen)
    def run(self):
        if self.future or not self.box:return
        self.invalidate();box=self.box;points=list(self.points) if self.points else None
        self.task="trace"
        self.future=self.pool.submit(trace_region,self.image,box,runtime=self.runtime,points=points,mask=self.mask.copy() if self.mask is not None else None)
        self.refresh();self.status.set("正在本机局部描摹，不调用 OCR 或云模型。")
        self.timer=self.window.after(80,self.poll)
    def poll(self):
        self.timer=None
        if not self.future.done():self.timer=self.window.after(80,self.poll);return
        try:
            value=self.future.result()
            if self.task=="sam":
                self.candidates=value;self.choose_candidates(value);return
            self.result=value
            im=self.result["preview"].copy();im.thumbnail((430,420),Image.Resampling.LANCZOS)
            bg=Image.new("RGBA",im.size,"white")
            from PIL import ImageDraw
            draw=ImageDraw.Draw(bg)
            for y in range(0,bg.height,12):
                for x in range(0,bg.width,12):
                    if (x//12+y//12)%2:draw.rectangle((x,y,x+11,y+11),fill="#dfe3e8")
            bg.alpha_composite(im);self.preview_photo=ImageTk.PhotoImage(bg,master=self.window);self.preview.configure(image=self.preview_photo)
            r=self.result["report"];self.status.set(f"原生矢量元素 {r['native_vector_nodes']}；嵌入位图 {r['raster_nodes']}；选区外不透明像素 {r['outside_alpha_pixels']}。请核对对象完整性。")
        except Exception as exc:
            if self.task=="sam":self.sam_options=None
            self.status.set("未完成："+str(exc)[:400])
        finally:self.future=None;self.refresh()
    def export(self):
        if not self.result or not self.review.get():return
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".svg",filetypes=[("SVG","*.svg")])
        if path:
            try:save_result(self.result,path,confirmed=True);self.status.set("已导出独立 SVG。")
            except Exception as exc:self.status.set("未导出："+str(exc)[:400])
    def append_result(self):
        if not self.result or not self.review.get() or self.on_add is None:return
        try:
            if self.on_add(self.result):
                self.invalidate();self.box=None;self.points=None;self.mask=None;self.candidates=[];self.draw();self.refresh();self.status.set("已追加；请框选下一个对象。")
        except Exception as exc:self.status.set("未追加："+str(exc)[:350])
    def assemble(self):
        if self.future is not None or self.on_assemble is None:return
        if self.result and not self.review.get():
            self.status.set("请核对当前结果，或重新框选后启动空画布。");return
        try:
            if self.on_assemble(self.result):
                self.previous=None;self.close()
        except Exception as exc:self.status.set("未启动组装："+str(exc)[:350])
    def replace(self):
        if not self.result or not self.review.get() or self.on_replace is None:return
        if self.on_replace(self.result):self.close()
    def open_editor(self):
        if not self.result or not self.review.get():return
        if self.on_open is None:
            self.status.set("原位替换模式请使用原位替换或导出独立 SVG。");return
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"object.svg";p.write_bytes(self.result["svg"]);doc=SVGDocument(p)
        ref=self.result["reference"].copy()
        # The new editor acquires its own modal grab. Do not restore the old
        # grab over it when closing this dialog.
        if self.on_open(doc,ref):
            self.previous=None
            self.close()
    def close(self):
        if self.future is not None:
            self.status.set("局部描摹尚在运行，结束后可关闭。");return False
        self.pool.shutdown(wait=False,cancel_futures=True);self.sam_session.clear()
        if self.timer is not None:self.window.after_cancel(self.timer);self.timer=None
        self.result=None;self.mask=None;self.candidates=[];self.preview_photo=None
        self.window.destroy()
        if self.previous is not None and self.previous.winfo_exists():self.previous.grab_set()
        return True
