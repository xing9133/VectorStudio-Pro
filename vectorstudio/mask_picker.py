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


class BrushPicker:
    """Independent strokes with per-stroke radius; preview before one commit."""
    def __init__(self,parent,image,region,callback):
        self.callback=callback;self.region=tuple(region);self.strokes=[]
        self.active=False;self.overflow=False;self.previous=parent.grab_current()
        x,y,X,Y=self.region;crop=image.crop(self.region).convert("RGB")
        if min(crop.size)<2:raise ValueError("Region too small")
        scale=min(5.,740/crop.width,470/crop.height)
        size=(max(1,round(crop.width*scale)),max(1,round(crop.height*scale)))
        self.sx=size[0]/crop.width;self.sy=size[1]/crop.height
        self.window=w=tk.Toplevel(parent);w.title("连续多笔矢量橡皮擦");w.transient(parent)
        ttk.Label(w,text="拖动鼠标擦除，松开后可继续下一笔；[ / ] 调整下一笔半径，撤回仅删除最后一笔。",padding=8,wraplength=740).pack()
        self.canvas=tk.Canvas(w,width=size[0],height=size[1],highlightthickness=0)
        self.canvas.pack(padx=8)
        self.photo=ImageTk.PhotoImage(crop.resize(size,Image.Resampling.LANCZOS),master=w)
        self.canvas.create_image(0,0,image=self.photo,anchor="nw")
        self.radius=tk.DoubleVar(w,8)
        controls=ttk.Frame(w,padding=5);controls.pack(fill="x")
        ttk.Label(controls,text="下一笔半径（原图像素）").pack(side="left")
        ttk.Scale(controls,from_=1,to=64,variable=self.radius,command=lambda _:self.draw()).pack(side="left",fill="x",expand=True)
        bar=ttk.Frame(w,padding=8);bar.pack(fill="x")
        ttk.Button(bar,text="撤回最后一笔",command=self.undo).pack(side="left")
        ttk.Button(bar,text="清空",command=self.clear).pack(side="left",padx=3)
        ttk.Button(bar,text="预览擦除",command=self.accept).pack(side="right")
        self.status=tk.StringVar(w)
        ttk.Label(w,textvariable=self.status,padding=6).pack()
        self.canvas.bind("<Button-1>",self.start)
        self.canvas.bind("<B1-Motion>",self.drag)
        self.canvas.bind("<ButtonRelease-1>",self.release)
        w.bind("<KeyPress-bracketleft>",lambda _:self.adjust(-2))
        w.bind("<KeyPress-bracketright>",lambda _:self.adjust(2))
        w.bind("<Control-z>",lambda _:self.undo())
        w.protocol("WM_DELETE_WINDOW",self.close);w.grab_set();self.canvas.focus_set();self.draw()

    def adjust(self,step):
        self.radius.set(min(64,max(1,self.radius.get()+step)));self.draw()

    def start(self,event):
        if self.overflow or len(self.strokes)>=16 or self.count()>=512:
            self.status.set("达到笔迹上限，请撤回或清空后继续。");return
        self.strokes.append({"points":[],"radius":float(self.radius.get())})
        self.active=True;self.drag(event)

    def count(self):
        return sum(len(s["points"]) for s in self.strokes)

    def drag(self,event):
        if not self.active:return
        x,y,X,Y=self.region
        p=(max(x,min(X,x+event.x/self.sx)),max(y,min(Y,y+event.y/self.sy)))
        points=self.strokes[-1]["points"]
        if points and (p[0]-points[-1][0])**2+(p[1]-points[-1][1])**2<1:return
        if len(points)>=256 or self.count()>=512:
            self.overflow=True;self.active=False;self.draw();return
        points.append(p);self.draw()

    def release(self,event):
        self.drag(event);self.active=False

    def undo(self):
        self.active=False;self.overflow=False
        if self.strokes:self.strokes.pop()
        self.draw()

    def clear(self):
        self.active=False;self.overflow=False;self.strokes=[];self.draw()

    def draw(self):
        self.canvas.delete("outline")
        x,y,_,_=self.region
        for stroke in self.strokes:
            pts=[((a-x)*self.sx,(b-y)*self.sy) for a,b in stroke["points"]]
            radius=stroke["radius"]*min(self.sx,self.sy)
            if len(pts)>1:self.canvas.create_line(*[v for p in pts for v in p],fill="#ff8b00",width=max(2,2*radius),capstyle=tk.ROUND,joinstyle=tk.ROUND,stipple="gray50",tags="outline")
            elif pts:
                a,b=pts[0];self.canvas.create_oval(a-radius,b-radius,a+radius,b+radius,outline="#ff8b00",width=2,tags="outline")
        suffix="；最后一笔超限，请撤回" if self.overflow else ""
        self.status.set(f"{len(self.strokes)}/16 笔；{self.count()}/512 采样点；下一笔半径 {self.radius.get():.1f}px"+suffix)

    def accept(self):
        if self.overflow or not self.strokes or self.active:
            self.status.set("请先完成笔迹；超限时撤回最后一笔。");return
        strokes=[{"points":list(s["points"]),"radius":s["radius"]} for s in self.strokes]
        self.close();self.callback(strokes)

    def close(self):
        self.window.destroy()
        if self.previous is not None and self.previous.winfo_exists():self.previous.grab_set()
