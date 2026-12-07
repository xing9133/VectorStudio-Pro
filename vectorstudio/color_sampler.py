"""Explicit eyedropper sampling of current visible composite pixels."""
import math
import numpy as np

def sample(image,x,y,*,radius=0):
    if type(radius) is not int or not 0<=radius<=8 or not all(math.isfinite(v) for v in (x,y)):
        raise ValueError("Invalid sample coordinates or radius")
    x,y=math.floor(x),math.floor(y);W,H=image.size
    if not(0<=x<W and 0<=y<H):raise ValueError("Sample outside canvas")
    pixels=np.asarray(image.convert("RGBA").crop((max(0,x-radius),max(0,y-radius),min(W,x+radius+1),min(H,y+radius+1)))).reshape(-1,4)
    opaque=pixels[pixels[:,3]==255,:3]
    if not len(opaque):raise ValueError("No opaque color in sample")
    rgb=np.round(np.median(opaque,axis=0)).astype(int)
    spread=int(np.max(np.abs(opaque.astype(int)-rgb)))
    return {"color":"#"+''.join(f"{v:02x}" for v in rgb),"point":[x+.5,y+.5],"opaque_samples":len(opaque),"spread":spread,"mixed":spread>20}

def pick(parent,image,region,callback):
    import tkinter as tk
    from tkinter import ttk
    from PIL import Image,ImageTk
    W,H=image.size
    x,y,X,Y=map(int,region)
    box=(max(0,x-24),max(0,y-24),min(W,X+24),min(H,Y+24))
    if box[0]>=box[2] or box[1]>=box[3]:raise ValueError("Invalid sample area")
    previous=parent.grab_current()
    win=tk.Toplevel(parent);win.title("吸管取色");win.transient(parent)
    crop=image.crop(box);scale=min(8,740/crop.width,470/crop.height)
    size=(max(1,round(crop.width*scale)),max(1,round(crop.height*scale)))
    pic=ImageTk.PhotoImage(crop.resize(size,Image.Resampling.NEAREST),master=win)
    cv=tk.Canvas(win,width=size[0],height=size[1],highlightthickness=0);cv.pack(padx=8,pady=8)
    cv.create_image(0,0,image=pic,anchor="nw");win.photo=pic
    var=tk.StringVar(win,"点击颜色，再确认；取自当前画布的可见像素。")
    ttk.Label(win,textvariable=var,wraplength=720).pack(padx=8)
    mode=tk.BooleanVar(win,False)
    chosen={}
    def reset():
        chosen.clear();ok.configure(state="disabled");var.set("请重新点击采样。")
    ttk.Checkbutton(win,text="3×3邻域中位数（适合均匀背景）",variable=mode,command=reset).pack()
    def click(e):
        chosen.clear();ok.configure(state="disabled")
        try:
            chosen.update(sample(image,box[0]+e.x*crop.width/size[0],box[1]+e.y*crop.height/size[1],radius=1 if mode.get() else 0))
        except ValueError as exc:var.set(str(exc));return
        var.set(chosen["color"]+("；邻域颜色混杂，请谨慎" if chosen["mixed"] else "；已取色"))
        swatch.configure(background=chosen["color"]);ok.configure(state="normal")
    def close():
        win.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def accept():
        if chosen:
            result=dict(chosen);close();callback(result)
    cv.bind("<Button-1>",click)
    swatch=tk.Label(win,text="    ",background="#ffffff");swatch.pack(pady=3)
    ok=ttk.Button(win,text="确认颜色",state="disabled",command=accept);ok.pack(pady=5)
    win.protocol("WM_DELETE_WINDOW",close);win.grab_set()
