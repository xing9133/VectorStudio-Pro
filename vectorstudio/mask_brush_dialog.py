"""Local mask review: add/remove foreground, with per-stroke undo."""
import tkinter as tk
from tkinter import ttk
from PIL import ImageTk,Image
from .region_mask import paint,overlay

class MaskBrush:
    def __init__(self,parent,image,mask,callback):
        self.image=image.copy();self.mask=mask.copy();self.callback=callback;self.history=[];self.last=None;self.before=None
        self.previous=parent.grab_current()
        self.window=w=tk.Toplevel(parent);w.title("前景 / 背景笔刷");w.transient(parent)
        self.mode=tk.StringVar(w,"remove");self.radius=tk.IntVar(w,5)
        scale=min(6,750/image.width,470/image.height);self.size=(max(1,round(image.width*scale)),max(1,round(image.height*scale)))
        self.sx=self.size[0]/image.width;self.sy=self.size[1]/image.height
        ttk.Label(w,text="绿色为保留区域；前景笔刷添加，背景笔刷去除。修正范围限定在原框内。",padding=8).pack()
        bar=ttk.Frame(w,padding=5);bar.pack(fill="x")
        for value,label in (("add","前景 +"),("remove","背景 −")):ttk.Radiobutton(bar,text=label,variable=self.mode,value=value).pack(side="left")
        ttk.Label(bar,text="半径 px").pack(side="left",padx=4)
        ttk.Spinbox(bar,from_=1,to=64,textvariable=self.radius,width=5).pack(side="left")
        ttk.Button(bar,text="撤回一笔",command=self.undo).pack(side="left",padx=6)
        self.canvas=tk.Canvas(w,width=self.size[0],height=self.size[1],highlightthickness=0);self.canvas.pack(padx=8)
        self.canvas.bind("<Button-1>",self.start);self.canvas.bind("<B1-Motion>",self.drag);self.canvas.bind("<ButtonRelease-1>",self.end)
        self.status=tk.StringVar(w);ttk.Label(w,textvariable=self.status,padding=5).pack()
        ttk.Button(w,text="确认修正掩膜",command=self.accept).pack(pady=8)
        w.bind("<Control-z>",lambda _:self.undo());w.protocol("WM_DELETE_WINDOW",self.close);w.grab_set();self.draw()
    def point(self,e):
        return (max(0,min(self.image.width-1,e.x/self.sx)),max(0,min(self.image.height-1,e.y/self.sy)))
    def start(self,e):
        try:
            radius=self.radius.get()
            if not 1<=radius<=64:raise ValueError()
        except (ValueError,tk.TclError):self.status.set("半径须在1–64之间");return
        self.before=self.mask.copy();self.last=self.point(e);self.r=radius;self.add=self.mode.get()=="add"
        self.mask=paint(self.mask,[self.last],self.r,self.add);self.draw()
    def drag(self,e):
        if self.last is None:return
        p=self.point(e);self.mask=paint(self.mask,[self.last,p],self.r,self.add);self.last=p;self.draw()
    def end(self,e):
        if self.last is None:return
        self.drag(e);self.history.append(self.before);self.history=self.history[-20:];self.last=None;self.before=None
    def undo(self):
        if self.last is None and self.history:self.mask=self.history.pop();self.draw()
    def draw(self):
        im=overlay(self.image,self.mask).resize(self.size,Image.Resampling.NEAREST);self.photo=ImageTk.PhotoImage(im,master=self.window)
        self.canvas.delete("all");self.canvas.create_image(0,0,image=self.photo,anchor="nw")
        self.status.set(f"保留像素 {int(self.mask.sum())}；最多撤回20笔")
    def accept(self):
        if self.last is not None or self.mask.sum()<16:self.status.set("请结束笔迹且保留至少16像素");return
        m=self.mask.copy();self.close();self.callback(m)
    def close(self):
        self.window.destroy()
        if self.previous is not None and self.previous.winfo_exists():self.previous.grab_set()
