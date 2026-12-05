"""Explicit scientific character insertion. No automatic transcription changes."""
import tkinter as tk
from tkinter import ttk, messagebox, colorchooser

SYMBOLS=("α","β","γ","δ","ε","κ","λ","μ","ρ","σ","τ","φ","ω","Δ","Ω","±","×","→","↑","↓","⊣","≤","≥","₀","₁","₂","₃","₄","₅","₆","₇","₈","₉","⁰","¹","²","³","⁴","⁵","⁶","⁷","⁸","⁹","⁺","⁻","₊","₋","−","°")
PRESETS=("NF-κB","HIF-1α","IFN-γ","TNF-α","IL-1β","Ca²⁺","O₂","H₂O₂","CO₂","μm")

def insert_symbol(entry,symbol):
    try:entry.delete("sel.first","sel.last")
    except tk.TclError:pass
    entry.insert("insert",symbol)
    entry.focus_set()

def palette(parent,entry,*,presets=False):
    frame=ttk.Frame(parent)
    for i,s in enumerate(SYMBOLS):
        ttk.Button(frame,text=s,width=3,command=lambda s=s:insert_symbol(entry,s)).grid(row=i//12,column=i%12,padx=1,pady=1)
    if presets:
        for i,s in enumerate(PRESETS):
            ttk.Button(frame,text=s,command=lambda s=s:insert_symbol(entry,s)).grid(row=4+i//5,column=(i%5)*2,columnspan=2,sticky="ew",padx=1,pady=1)
    return frame

class TextProperties(tk.Toplevel):
    def __init__(self,parent,node,apply):
        super().__init__(parent);self.title("科研文字属性");self.transient(parent)
        self.previous=parent.grab_current();self.apply=apply
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.vars={}
        styles={k.strip():v.strip() for k,v in (item.split(":",1) for item in node.get("style","").split(";") if ":" in item)}
        def current(key,default):return styles.get(key,node.get(key,default))
        fields=[("text","文字",node.text or ""),("font_family","字体（本机已安装）",current("font-family","Arial")),
                ("font_size","字号（SVG单位）",current("font-size","12")),
                ("fill","文字颜色（#RRGGBB / none）",current("fill","#000000")),
                ("font_weight","字重", "bold" if current("font-weight","normal") in {"bold","700"} else "normal"),
                ("font_style","字形","italic" if current("font-style","normal")=="italic" else "normal")]
        body=ttk.Frame(self,padding=12);body.pack(fill="both",expand=True);body.columnconfigure(1,weight=1)
        for i,(key,label,value) in enumerate(fields):
            ttk.Label(body,text=label).grid(row=i,column=0,sticky="w",pady=3)
            var=tk.StringVar(self,value);self.vars[key]=var
            if key in {"font_weight","font_style"}:
                w=ttk.Combobox(body,textvariable=var,values=("normal","bold") if key=="font_weight" else ("normal","italic"),state="readonly")
            else:w=ttk.Entry(body,textvariable=var,width=40)
            w.grid(row=i,column=1,sticky="ew",pady=3)
            if key=="text":self.entry=w
            if key=="fill":ttk.Button(body,text="选色",command=self.pick).grid(row=i,column=2)
        self.initial={k:v.get() for k,v in self.vars.items()}
        palette(body,self.entry,presets=True).grid(row=6,column=0,columnspan=3,pady=8)
        ttk.Label(body,text="快捷字符为 Unicode，显示及导出依赖字体支持。不会自动更改科学术语。",wraplength=510).grid(row=7,column=0,columnspan=3)
        ttk.Button(body,text="应用",command=self.save).grid(row=8,column=1,sticky="e",pady=5)
        ttk.Button(body,text="取消",command=self.close).grid(row=8,column=2)
        self.grab_set();self.entry.focus_set()

    def pick(self):
        color=colorchooser.askcolor(parent=self)[1]
        if color:self.vars["fill"].set(color)

    def save(self):
        try:
            values={k:v.get() for k,v in self.vars.items() if v.get()!=self.initial[k]}
            if "font_size" in values:values["font_size"]=float(values["font_size"])
            if values:self.apply(values)
        except Exception as exc:messagebox.showerror("未应用",str(exc),parent=self);return
        self.close()

    def close(self):
        self.destroy()
        if self.previous is not None and self.previous.winfo_exists():self.previous.grab_set()
