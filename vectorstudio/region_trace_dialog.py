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
    def __init__(self,parent,image,runtime,on_open):
        self.image=image.copy();self.runtime=runtime;self.on_open=on_open
        self.pool=ThreadPoolExecutor(max_workers=1);self.future=None;self.timer=None
        self.box=None;self.points=None;self.result=None;self.mapping=None;self.drag=None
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
        self.trace=ttk.Button(bar,text="局部 Cell64 复刻",command=self.run,state="disabled");self.trace.pack(side="left",padx=3)
        self.save=ttk.Button(bar,text="导出独立 SVG…",command=self.export,state="disabled");self.save.pack(side="right",padx=3)
        self.edit=ttk.Button(bar,text="进入独立对象编辑",command=self.open_editor,state="disabled");self.edit.pack(side="right",padx=3)
        self.review=tk.BooleanVar(w,False)
        self.review_button=ttk.Checkbutton(w,text="已核对边界及外观（框选本身不保证语义完整）",variable=self.review,command=self.refresh,state="disabled");self.review_button.pack(anchor="w",padx=12)
        self.status=tk.StringVar(w,"请在左侧框选对象。矩形模式保留框内背景，套索模式仅保留选区。")
        ttk.Label(w,textvariable=self.status,wraplength=950,padding=8).pack(fill="x")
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
        for btn in (self.trace,self.lasso):btn.configure(state="normal" if idle and self.box else "disabled")
        self.review_button.configure(state="normal" if idle and self.result else "disabled")
        for btn in (self.save,self.edit):btn.configure(state="normal" if idle and self.result and self.review.get() else "disabled")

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
        self.points=None;self.invalidate();self.draw();self.status.set("已框选。可直接复刻矩形，或进一步套索去除框内背景。")
    def pick(self):
        if self.future or not self.box:return
        from .mask_picker import PolygonPicker
        def chosen(pts):
            self.points=pts;self.invalidate();self.draw();self.status.set("已选轮廓，请局部复刻。")
        PolygonPicker(self.window,self.image,self.box,chosen)
    def run(self):
        if self.future or not self.box:return
        self.invalidate();box=self.box;points=list(self.points) if self.points else None
        self.future=self.pool.submit(trace_region,self.image,box,runtime=self.runtime,points=points)
        self.refresh();self.status.set("正在本机局部描摹，不调用 OCR 或云模型。")
        self.timer=self.window.after(80,self.poll)
    def poll(self):
        self.timer=None
        if not self.future.done():self.timer=self.window.after(80,self.poll);return
        try:
            self.result=self.future.result()
            im=self.result["preview"].copy();im.thumbnail((430,420),Image.Resampling.LANCZOS)
            bg=Image.new("RGBA",im.size,"white")
            from PIL import ImageDraw
            draw=ImageDraw.Draw(bg)
            for y in range(0,bg.height,12):
                for x in range(0,bg.width,12):
                    if (x//12+y//12)%2:draw.rectangle((x,y,x+11,y+11),fill="#dfe3e8")
            bg.alpha_composite(im);self.preview_photo=ImageTk.PhotoImage(bg,master=self.window);self.preview.configure(image=self.preview_photo)
            r=self.result["report"];self.status.set(f"原生矢量元素 {r['native_vector_nodes']}；嵌入位图 {r['raster_nodes']}；选区外不透明像素 {r['outside_alpha_pixels']}。请核对对象完整性。")
        except Exception as exc:self.status.set("未完成："+str(exc)[:400])
        finally:self.future=None;self.refresh()
    def export(self):
        if not self.result or not self.review.get():return
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".svg",filetypes=[("SVG","*.svg")])
        if path:
            try:save_result(self.result,path,confirmed=True);self.status.set("已导出独立 SVG。")
            except Exception as exc:self.status.set("未导出："+str(exc)[:400])
    def open_editor(self):
        if not self.result or not self.review.get():return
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
        self.pool.shutdown(wait=False,cancel_futures=True);self.window.destroy()
        if self.previous is not None and self.previous.winfo_exists():self.previous.grab_set()
        return True
