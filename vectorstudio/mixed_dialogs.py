"""Reviewed guided connector and local live-text dialogs."""
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
from PIL import Image,ImageTk
from xml.etree import ElementTree as ET
from .mixed_reconstruction import guided_path,add_guided,text_candidate,add_text,canvas
from .svg_document import NS,white,render,xml

def guided_dialog(editor):
    box=tuple(editor.region);x,y,X,Y=box
    source=editor.original.crop(box)
    scale=min(6.,650/source.width,350/source.height)
    size=(max(1,round(source.width*scale)),max(1,round(source.height*scale)))
    sx,sy=size[0]/source.width,size[1]/source.height
    parent=editor.window;prior=parent.grab_current();w=tk.Toplevel(parent);w.title("点选折线 / 贝塞尔连接符");w.transient(parent)
    ttk.Label(w,text="按信号方向点击起点、转折点、终点。曲线模式第二点为贝塞尔控制点。",padding=8).pack()
    cv=tk.Canvas(w,width=size[0],height=size[1],highlightthickness=0);cv.pack(padx=8)
    ph=ImageTk.PhotoImage(white(source).resize(size),master=w)
    points=[];state=xml(editor.doc.root);proposal=None
    bar=ttk.Frame(w,padding=6);bar.pack(fill="x")
    mode=tk.StringVar(w,"polyline");kind=tk.StringVar(w,"arrow");width=tk.StringVar(w,"2");head=tk.StringVar(w,"8");color=tk.StringVar(w,"#333333")
    for var,opts in ((mode,("polyline","curve")),(kind,("arrow","inhibition","line"))):
        ttk.Combobox(bar,textvariable=var,values=opts,state="readonly",width=10).pack(side="left",padx=3)
    for label,var in (("线宽",width),("箭头",head),("色值",color)):
        ttk.Label(bar,text=label).pack(side="left");ttk.Entry(bar,textvariable=var,width=9).pack(side="left",padx=2)
    status=tk.StringVar(w,"尚未选点");ttk.Label(w,textvariable=status,padding=5).pack()
    prev=ttk.Label(w);prev.pack()
    def draw():
        nonlocal proposal
        proposal=None;prev.configure(image="");confirm.configure(state="disabled")
        cv.delete("all");cv.create_image(0,0,image=ph,anchor="nw")
        pts=[((a-x)*sx,(b-y)*sy) for a,b in points]
        if len(pts)>1:cv.create_line(*[v for p in pts for v in p],fill="#2288cc",dash=(3,2))
        for i,(a,b) in enumerate(pts):
            cv.create_oval(a-3,b-3,a+3,b+3,fill="#2288cc");cv.create_text(a+8,b-8,text=str(i+1),fill="#224466")
        status.set(f"已选 {len(points)} 点；请预览确认")
    def click(e):
        if len(points)>=32:return
        points.append((round(x+max(0,min(size[0]-1,e.x))/sx,3),round(y+max(0,min(size[1]-1,e.y))/sy,3)));draw()
    def back():
        if points:points.pop()
        draw()
    def reverse():
        points.reverse();draw()
    def review():
        nonlocal proposal
        proposal=None;confirm.configure(state="disabled")
        try:
            opts=dict(curve=mode.get()=="curve",kind=kind.get(),color=color.get(),width=float(width.get()),head=float(head.get()))
            attrs=guided_path(points,**opts)
            root=canvas(source.size);root.set("viewBox",f"{x} {y} {X-x} {Y-y}")
            ET.SubElement(root,"{"+NS+"}path",attrs)
            im=render(root);bounds=im.getchannel("A").getbbox()
            if not bounds or bounds[0]==0 or bounds[1]==0 or bounds[2]>=source.width or bounds[3]>=source.height:raise ValueError("箭头触及选区边界，请扩大原图框选")
            prev.photo=ImageTk.PhotoImage(white(im).resize(size),master=w);prev.configure(image=prev.photo)
            proposal=(tuple(points),opts);confirm.configure(state="normal");status.set("请核对下方实际矢量预览和方向。")
        except Exception as exc:status.set(str(exc)[:300])
    def close():
        w.destroy()
        if prior is not None and prior.winfo_exists():prior.grab_set()
    def apply():
        if proposal is None:return
        try:
            if xml(editor.doc.root)!=state:raise ValueError("画布已改变")
            key=add_guided(editor.doc,proposal[0],confirmed=True,**proposal[1])
        except Exception as exc:status.set(str(exc)[:300]);return
        close();editor.mixed_added(key)
    buttons=ttk.Frame(w,padding=6);buttons.pack()
    for label,fn in (("撤回一点",back),("反转方向",reverse),("预览",review)):ttk.Button(buttons,text=label,command=fn).pack(side="left",padx=3)
    confirm=ttk.Button(buttons,text="确认添加",command=apply,state="disabled");confirm.pack(side="left")
    for var in (mode,kind,width,head,color):var.trace_add("write",lambda *_:draw())
    cv.bind("<Button-1>",click);w.protocol("WM_DELETE_WINDOW",close);w.grab_set();draw()
    return w

def text_dialog(editor):
    box=tuple(editor.region);x,y,X,Y=box;source=editor.original.crop(box)
    parent=editor.window;prior=parent.grab_current();w=tk.Toplevel(parent);w.title("框选文字 → 原生 Text");w.transient(parent)
    pool=ThreadPoolExecutor(max_workers=1);future=None;proposal=None;state=xml(editor.doc.root)
    pane=ttk.Frame(w,padding=10);pane.pack()
    scale=min(6.,600/source.width,160/source.height);size=(max(1,round(source.width*scale)),max(1,round(source.height*scale)))
    photo=ImageTk.PhotoImage(white(source).resize(size),master=w);ttk.Label(pane,image=photo).grid(row=0,column=0,columnspan=2,pady=4);w.source_photo=photo
    content=tk.StringVar(w);family=tk.StringVar(w,"Arial");color=tk.StringVar(w,"#222222");weight=tk.StringVar(w,"normal");language=tk.StringVar(w,"eng")
    for i,(label,var) in enumerate((("正确文字",content),("字体",family),("色值",color),("字重",weight),("OCR 语言",language)),1):
        ttk.Label(pane,text=label).grid(row=i,column=0,sticky="w")
        control=ttk.Combobox(pane,textvariable=var,values=("normal","bold"),state="readonly") if var==weight else ttk.Entry(pane,textvariable=var,width=48)
        control.grid(row=i,column=1,sticky="ew",pady=2)
    status=tk.StringVar(w,"手工输入或按需运行本机 OCR；必须校对。");ttk.Label(pane,textvariable=status,wraplength=620).grid(row=6,column=0,columnspan=2,pady=4)
    prev=ttk.Label(pane);prev.grid(row=7,column=0,columnspan=2,pady=4)
    def invalidate(*_):
        nonlocal proposal
        proposal=None;confirm.configure(state="disabled");replace.configure(state="disabled");prev.configure(image="")
    def review():
        nonlocal proposal
        try:
            proposal=text_candidate(editor.original,box,content.get(),family=family.get(),color=color.get(),weight=weight.get())
            prev.photo=ImageTk.PhotoImage(white(proposal["preview"]).resize(size),master=w);prev.configure(image=prev.photo)
            confirm.configure(state="normal");replace.configure(state="normal" if editor.tree.selection() else "disabled")
            status.set(f"字号 {proposal['font_size']:.2f}；核对预览。添加不擦除旧字，替换需选中旧路径。")
        except Exception as exc:invalidate();status.set(str(exc)[:300])
    def close():
        if future is not None:status.set("本机 OCR 运行中，结束后可关闭。");return
        pool.shutdown(wait=False,cancel_futures=True);w.destroy()
        if prior is not None and prior.winfo_exists():prior.grab_set()
    def apply():
        if proposal is None or future is not None:return
        try:
            if xml(editor.doc.root)!=state:raise ValueError("画布已改变")
            key=add_text(editor.doc,editor.original,proposal,confirmed=True)
        except Exception as exc:status.set(str(exc)[:300]);return
        close();editor.mixed_added(key)
    def replace_old():
        if proposal is None or future is not None:return
        if xml(editor.doc.root)!=state:status.set("画布已改变");return
        text=content.get();fmt=(family.get(),color.get(),weight.get());close()
        editor.replace_outlined_text(content=text,format_hint=fmt)
    def scan():
        nonlocal future
        if future is not None:return
        invalidate();lang=language.get();ocr.configure(state="disabled");preview.configure(state="disabled")
        def work():
            from .labels import scan_labels
            with TemporaryDirectory() as tmp:
                p=Path(tmp)/"source.png";editor.original.save(p)
                return scan_labels(p,language=lang,regions=[(x,y,X-x,Y-y)])["labels"]
        future=pool.submit(work);status.set("本机 OCR 仅识别选区。");w.after(80,poll)
    def poll():
        nonlocal future
        if not future.done():w.after(80,poll);return
        try:
            rows=future.result();content.set(" ".join(r["text"] for r in rows));status.set(f"检出 {len(rows)} 项，请校对为单行科研标签。")
        except Exception as exc:status.set(str(exc)[:300])
        finally:future=None;ocr.configure(state="normal");preview.configure(state="normal")
    bar=ttk.Frame(pane);bar.grid(row=8,column=0,columnspan=2)
    ocr=ttk.Button(bar,text="局部 OCR（可选）",command=scan);ocr.pack(side="left",padx=3)
    preview=ttk.Button(bar,text="预览",command=review);preview.pack(side="left",padx=3)
    confirm=ttk.Button(bar,text="添加原生文字",command=apply,state="disabled");confirm.pack(side="left",padx=3)
    replace=ttk.Button(bar,text="替换所选旧字",command=replace_old,state="disabled");replace.pack(side="left",padx=3)
    for var in (content,family,color,weight):var.trace_add("write",invalidate)
    w.protocol("WM_DELETE_WINDOW",close);w.grab_set()
    return w
