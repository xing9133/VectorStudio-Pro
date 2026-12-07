"""User-drawn polygon over the original source, followed by explicit path review."""
import tkinter as tk
from tkinter import ttk
from PIL import Image,ImageTk

class PolygonPicker:
    def __init__(self,parent,image,region,callback):
        self.callback=callback;self.region=tuple(region);self.points=[]
        self.previous=parent.grab_current()
        self.window=w=tk.Toplevel(parent);w.title("科研对象轮廓套索");w.transient(parent)
        x,y,X,Y=self.region;crop=image.crop(self.region).convert("RGB")
        if min(crop.size)<2:raise ValueError("Region too small")
        scale=min(5.,720/crop.width,460/crop.height)
        size=(max(1,round(crop.width*scale)),max(1,round(crop.height*scale)))
        self.sx=size[0]/crop.width;self.sy=size[1]/crop.height
        ttk.Label(w,text="沿待提取对象点击轮廓顶点（至少3点）。不要包含附近文字或箭头。",padding=8,wraplength=720).pack()
        self.canvas=tk.Canvas(w,width=size[0],height=size[1],highlightthickness=0)
        self.canvas.pack(padx=8)
        self.photo=ImageTk.PhotoImage(crop.resize(size,Image.Resampling.LANCZOS),master=w)
        self.canvas.create_image(0,0,image=self.photo,anchor="nw")
        self.canvas.bind("<Button-1>",self.add)
        bar=ttk.Frame(w,padding=8);bar.pack(fill="x")
        ttk.Button(bar,text="撤回一点",command=self.undo).pack(side="left")
        ttk.Button(bar,text="清空",command=self.clear).pack(side="left",padx=3)
        ttk.Button(bar,text="计算覆盖率",command=self.accept).pack(side="right")
        self.status=tk.StringVar(w,"0 个顶点")
        ttk.Label(w,textvariable=self.status,padding=6).pack()
        w.protocol("WM_DELETE_WINDOW",self.close);w.grab_set()

    def add(self,event):
        if len(self.points)>=128:return
        x,y,X,Y=self.region
        p=(max(x,min(X,x+event.x/self.sx)),max(y,min(Y,y+event.y/self.sy)))
        if not self.points or p!=self.points[-1]:self.points.append(p)
        self.draw()

    def undo(self):
        if self.points:self.points.pop()
        self.draw()

    def clear(self):
        self.points=[];self.draw()

    def draw(self):
        self.canvas.delete("outline")
        x,y,_,_=self.region
        pts=[((a-x)*self.sx,(b-y)*self.sy) for a,b in self.points]
        if len(pts)>1:self.canvas.create_line(*[v for p in pts+([pts[0]] if len(pts)>2 else []) for v in p],fill="#ff8b00",width=2,tags="outline")
        for a,b in pts:self.canvas.create_oval(a-2,b-2,a+2,b+2,fill="#ff8b00",tags="outline")
        self.status.set(f"{len(pts)} 个顶点")

    def accept(self):
        if len(self.points)<3:self.status.set("至少3个顶点");return
        points=list(self.points);self.close();self.callback(points)

    def close(self):
        self.window.destroy()
        if self.previous is not None and self.previous.winfo_exists():self.previous.grab_set()

def review(parent,result,callback):
    dlg=tk.Toplevel(parent);dlg.title("审核轮廓覆盖率候选");dlg.transient(parent)
    previous=parent.grab_current()
    ttk.Label(dlg,text="仅完全位于套索内的路径预选；其他路径需人工勾选。覆盖率来自单独渲染，不代表生物学归属或可见范围。",padding=8,wraplength=720).pack()
    lst=tk.Listbox(dlg,width=85,height=15,selectmode="extended",exportselection=False)
    rows=result["rows"]
    for i,r in enumerate(rows):
        kind="完整" if r["whole"] else ("高覆盖" if r["near"] else "跨界")
        lst.insert("end",f"{kind} | {r['coverage']:.1%} | {r['kind']} | {r['id']} | {r['fill']}")
        if r["whole"]:lst.selection_set(i)
    lst.pack(fill="both",expand=True,padx=8)
    ttk.Label(dlg,text=f"完整 {len(result['whole'])} / 高覆盖 {len(result['near'])} / 有交集 {len(rows)}。Ctrl 多选；不会自动组合。",padding=6).pack()
    def close():
        dlg.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def choose():
        keys=[rows[i]["id"] for i in lst.curselection()]
        close();callback(keys)
    ttk.Button(dlg,text="选中审核后的路径",command=choose).pack(pady=8)
    dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()


class BrushPicker(PolygonPicker):
    """One continuous brush stroke per preview; radius in source pixels."""
    def __init__(self,parent,image,region,callback):
        super().__init__(parent,image,region,callback)
        self.window.title("自由笔刷矢量橡皮擦")
        self.radius=tk.DoubleVar(self.window,8)
        controls=ttk.Frame(self.window,padding=5);controls.pack(fill="x")
        ttk.Label(controls,text="笔刷半径（原图像素）").pack(side="left")
        ttk.Scale(controls,from_=1,to=64,variable=self.radius,command=lambda _:self.draw()).pack(side="left",fill="x",expand=True)
        self.canvas.bind("<Button-1>",self.start)
        self.canvas.bind("<B1-Motion>",self.drag)
        self.draw()

    def start(self,event):
        self.points=[];self.drag(event)

    def drag(self,event):
        x,y,X,Y=self.region
        p=(max(x,min(X,x+event.x/self.sx)),max(y,min(Y,y+event.y/self.sy)))
        if len(self.points)>=256:return
        if not self.points or (p[0]-self.points[-1][0])**2+(p[1]-self.points[-1][1])**2>=1:
            self.points.append(p);self.draw()

    def draw(self):
        self.canvas.delete("outline")
        x,y,_,_=self.region
        pts=[((a-x)*self.sx,(b-y)*self.sy) for a,b in self.points]
        radius=self.radius.get()*min(self.sx,self.sy)
        if len(pts)>1:self.canvas.create_line(*[v for p in pts for v in p],fill="#ff8b00",width=max(2,2*radius),capstyle=tk.ROUND,joinstyle=tk.ROUND,stipple="gray50",tags="outline")
        elif pts:
            a,b=pts[0];self.canvas.create_oval(a-radius,b-radius,a+radius,b+radius,outline="#ff8b00",width=2,tags="outline")
        self.status.set(f"拖动鼠标绘制一笔；半径 {self.radius.get():.1f}px；{len(pts)} / 256 采样点")

    def accept(self):
        if not self.points:self.status.set("请先绘制一笔");return
        points=list(self.points);radius=self.radius.get();self.close();self.callback(points,radius)
