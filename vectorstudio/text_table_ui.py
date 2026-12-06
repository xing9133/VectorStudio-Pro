"""Native-label property table embedded in the existing vector editor."""
import tkinter as tk
from tkinter import ttk,messagebox,simpledialog,colorchooser
from .text_table import native_rows,validate_format,replace_text,set_hidden

def format_dialog(parent,initial=None,title="文字格式"):
    """Blank values mean unchanged/automatic, never a guessed OCR attribute."""
    initial=initial or {};w=tk.Toplevel(parent);w.title(title);w.transient(parent)
    prior=parent.grab_current();result=None
    body=ttk.Frame(w,padding=12);body.pack(fill="both",expand=True)
    vars={}
    for i,(key,label,choices) in enumerate((
        ("font_family","字体",("","Arial","Helvetica","Times New Roman","Calibri","Microsoft YaHei")),
        ("font_size","字号（SVG单位）",()),
        ("fill","颜色 #RRGGBB",()),
        ("font_weight","字重",("","normal","bold")),
        ("font_style","字形",("","normal","italic")))):
        ttk.Label(body,text=label).grid(row=i,column=0,sticky="w",pady=3)
        v=vars[key]=tk.StringVar(w,str(initial.get(key,"")))
        widget=ttk.Combobox(body,textvariable=v,values=choices,width=23) if choices else ttk.Entry(body,textvariable=v,width=25)
        widget.grid(row=i,column=1,sticky="ew")
        if key=="fill":
            def pick():
                color=colorchooser.askcolor(parent=w)[1]
                if color:vars["fill"].set(color)
            ttk.Button(body,text="选色",command=pick).grid(row=i,column=2)
    ttk.Label(body,text="空白表示不设置该属性；字号是画布单位，并非固定印刷磅值。",wraplength=390).grid(row=5,column=0,columnspan=3,pady=6)
    def accept():
        nonlocal result
        try:
            values={k:v.get().strip() for k,v in vars.items() if v.get().strip()}
            if "font_size" in values:values["font_size"]=float(values["font_size"])
            result=validate_format(values)
        except (TypeError,ValueError) as e:messagebox.showerror("格式无效",str(e),parent=w);return
        w.destroy()
    ttk.Button(body,text="应用",command=accept).grid(row=6,column=1,sticky="e")
    ttk.Button(body,text="取消",command=w.destroy).grid(row=6,column=2)
    w.grab_set();parent.wait_window(w)
    if prior is not None and prior.winfo_exists():prior.grab_set()
    return result

class TextTable:
    def __init__(self,parent,editor):
        self.editor=editor;self.frame=ttk.Frame(parent,padding=4);self.updating=False
        bar=ttk.Frame(self.frame);bar.pack(fill="x")
        self.query=tk.StringVar(bar);self.low=tk.BooleanVar(bar,False)
        ttk.Entry(bar,textvariable=self.query,width=16).pack(side="left",fill="x",expand=True)
        ttk.Checkbutton(bar,text="低置信度",variable=self.low,command=self.refresh).pack(side="left")
        self.query.trace_add("write",lambda *_:self.refresh())
        body=ttk.Frame(self.frame);body.pack(fill="both",expand=True)
        self.table=ttk.Treeview(body,columns=("text","font","size","color","weight","confidence","state"),show="headings",selectmode="extended",height=8)
        for k,label,width in (("text","文字",145),("font","字体",100),("size","字号",55),("color","颜色",75),("weight","字重",50),("confidence","OCR置信度",78),("state","状态",68)):
            self.table.heading(k,text=label);self.table.column(k,width=width,minwidth=35,stretch=False)
        y=ttk.Scrollbar(body,orient="vertical",command=self.table.yview);x=ttk.Scrollbar(body,orient="horizontal",command=self.table.xview)
        self.table.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        y.pack(side="right",fill="y");x.pack(side="bottom",fill="x");self.table.pack(fill="both",expand=True)
        self.table.bind("<<TreeviewSelect>>",self.select);self.table.bind("<Double-1>",self.edit)
        self.details=tk.StringVar(self.frame);ttk.Label(self.frame,textvariable=self.details,wraplength=300).pack(fill="x",pady=3)
        self.swatch=tk.Label(self.frame,text="颜色预览",anchor="w");self.swatch.pack(fill="x")
        for pairs in ((("编辑文字",self.edit),("选中格式",self.format_selected),("全部格式",self.format_all)),
                      (("查找替换",self.replace),("隐藏选中",lambda:self.visibility(True)),("显示选中",lambda:self.visibility(False))),
                      (("隐藏全部文字",lambda:self.visibility(True,True)),("显示全部文字",lambda:self.visibility(False,True)))):
            row=ttk.Frame(self.frame);row.pack(fill="x",pady=2)
            for label,fn in pairs:ttk.Button(row,text=label,command=fn).pack(side="left",padx=2)
        ttk.Label(self.frame,text="仅编辑原生单行文本；复杂 tspan / 锁定项保留。路径化旧字不会自动变成文字。",wraplength=300).pack(fill="x")
    def refresh(self):
        selected=set(self.editor.tree.selection());self.updating=True
        try:
            children=self.table.get_children()
            if children:self.table.delete(*children)
            rows=native_rows(self.editor.doc);q=self.query.get().casefold()
            for r in rows:
                if q and q not in r["text"].casefold():continue
                if self.low.get() and (r["confidence"] is None or r["confidence"]>=95):continue
                self.table.insert("","end",iid=r["id"],values=(r["text"],r["font"],r["size"],r["fill"],r["weight"],"—" if r["confidence"] is None else f'{r["confidence"]:.1f}%',("只读" if not r["editable"] else "隐藏" if r["hidden"] else "可编辑")))
            keep=[k for k in selected if self.table.exists(k)]
            if keep:self.table.selection_set(keep);self.table.see(keep[0])
            self.details.set(f"原生文字 {len(rows)} 项 · 当前显示 {len(self.table.get_children())} 项")
        finally:self.updating=False
    def sync_selection(self):
        self.updating=True
        try:
            keys=[k for k in self.editor.tree.selection() if self.table.exists(k)]
            if keys:self.table.selection_set(keys);self.table.see(keys[0])
            else:
                current=self.table.selection()
                if current:self.table.selection_remove(*current)
            self.show_color()
        finally:self.updating=False
    def show_color(self):
        keys=self.table.selection();color=self.table.set(keys[0],"color") if keys else ""
        import re
        valid=re.fullmatch(r"#[0-9a-fA-F]{6}",color)
        if valid:
            r,g,b=(int(color[i:i+2],16) for i in (1,3,5))
            self.swatch.configure(bg=color,fg="#000000" if (299*r+587*g+114*b)>140000 else "#ffffff",text=color)
        else:self.swatch.configure(bg=self.frame.winfo_toplevel().cget("background"),fg="#444444",text="无单一 RGB 颜色")
    def select(self,_=None):
        if self.updating:return
        keys=tuple(self.table.selection())
        if not keys or keys==tuple(self.editor.tree.selection()):return
        self.editor.tree.selection_set(keys);self.editor.tree.see(keys[0]);self.editor.select();self.show_color()
    def editable_keys(self,all_rows=False):
        chosen=set(self.table.selection());rows=native_rows(self.editor.doc)
        keys=[r["id"] for r in rows if r["editable"] and (all_rows or r["id"] in chosen)]
        if not keys:self.editor.status.set("没有可编辑的原生文字。")
        return keys
    def edit(self,_=None):
        keys=self.editable_keys()
        if len(keys)!=1:return
        self.editor.tree.selection_set(keys);self.editor.select();self.editor.text()
    def apply_format(self,all_rows):
        keys=self.editable_keys(all_rows)
        if not keys:return
        values=format_dialog(self.editor.window,title=f"格式修改 · {len(keys)} 项")
        if values:self.editor.execute(lambda:self.editor.doc.style_many(keys,**values))
    def format_selected(self):self.apply_format(False)
    def format_all(self):self.apply_format(True)
    def replace(self):
        keys=self.editable_keys()
        if not keys:return
        old=simpledialog.askstring("查找","区分大小写 · 在选中文字中查找",parent=self.editor.window)
        if not old:return
        new=simpledialog.askstring("替换","输入替换内容（可为空）",parent=self.editor.window)
        if new is None:return
        count=sum(old in (self.editor.doc.nodes[k].text or "") for k in keys)
        if count and messagebox.askyesno("核对替换",f"将在 {count} 项文字中执行 {old!r} → {new!r}；请确认科学术语。",parent=self.editor.window):
            self.editor.execute(lambda:replace_text(self.editor.doc,keys,old,new))
    def visibility(self,hidden,all_rows=False):
        keys=self.editable_keys(all_rows)
        if keys:self.editor.execute(lambda:set_hidden(self.editor.doc,keys,hidden))
