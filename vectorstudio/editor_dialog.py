"""Shared Tk editor for ordinary and reviewed SVG reconstruction outputs."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageTk
from .svg_document import SVGDocument, tag, white, xml
from .project_file import save_project


class EditorDialog:
    def __init__(self,parent,original,snapshot,stem,*,document=None,blank=False,asset_library=None,region_runtime_paths=None):
        self.stem=stem
        self.blank=blank
        self.asset_panel=None
        self.asset_library=asset_library
        self.region_runtime_paths=region_runtime_paths;self.region_replace_dialog=None;self.region_add_dialog=None
        if document is None:
            with TemporaryDirectory() as tmp:
                path=Path(tmp)/"input.svg";snapshot(path)
                self.doc=SVGDocument(path)
        else:self.doc=document
        self.saved_state=xml(self.doc.root)
        self.original=original.convert("RGBA")
        self.preview=self.doc.preview()
        self.window=w=tk.Toplevel(parent)
        self.previous_grab=parent.grab_current()
        self.pptx=None
        self.quality_dialog=None
        self.text_restore_dialog=None
        self.region_request=None
        self.selected=None
        self.selected_keys=()
        self.box=None
        self.drag=None
        self.point_drag=None
        self.handle_drag=None
        self.handle_points={}
        self.clipboard_snapshot=None
        self.paste_count=0
        self.points=[]
        self.photos=[None,None]
        self.mapping=None
        self.source_mapping=None
        self.region=None
        self.region_start=None
        self.zoom=tk.DoubleVar(w,1)
        self.overlay=tk.BooleanVar(w,False)
        self.anchor_mode=tk.BooleanVar(w,False)
        self.status=tk.StringVar(w,"右图点击选取，Shift 多选，Ctrl 切换重叠对象；可关闭直接选择使用对象树。")
        from . import ui_theme as theme
        w.configure(bg=theme.BG)
        w.title("VectorStudio Pro · SVG 对象编辑")
        w.geometry("1420x850");w.minsize(1024,640)
        w.transient(parent);w.protocol("WM_DELETE_WINDOW",self.close)
        header=ttk.Frame(w,padding=(14,10,14,4));header.pack(fill="x")
        ttk.Label(header,text="矢量编辑工作台",style="Title.TLabel").pack(side="left")
        ttk.Label(header,text=self.stem[:55],style="Muted.TLabel").pack(side="left",padx=12)
        ttk.Button(header,text="专业导出…",command=self.export_pptx,style="Primary.TButton").pack(side="right")
        ttk.Button(header,text="保存新 SVG",command=self.save).pack(side="right",padx=4)
        ttk.Button(header,text="保存项目…",command=self.save_session).pack(side="right",padx=4)

        bar=ttk.Frame(w,padding=(12,4));bar.pack(fill="x")
        def menu(label,items):
            btn=ttk.Menubutton(bar,text=label);m=tk.Menu(btn,tearoff=False)
            for title,cmd in items:m.add_command(label=title,command=cmd)
            btn.configure(menu=m);btn.pack(side="left",padx=3)
        for title,fn in (("撤销",self.undo),("重做",self.redo),("添加文字…",self.new_text),("局部换字…",self.replace_outlined_text),("OCR（可选）…",self.open_text_restore),("文字属性…",self.text)):
            ttk.Button(bar,text=title,command=fn).pack(side="left",padx=2)
        menu("对象 ▾",(("进入所选对象内部",self.enter_object_scope),("返回上一层",self.leave_object_scope),("移动",self.move_dialog),("缩放/旋转",self.transform_dialog),("组合",self.group),("确认为独立科研对象…",self.confirm_object),("导出所选对象 SVG…",self.export_selected_object),("收藏所选科研对象…",self.collect_selected_object),("从本地 SVG 替换…",self.replace_local_svg),("取消组合",self.ungroup),("隐藏/显示",self.toggle),("锁定/解锁",self.toggle_lock),("前移",lambda:self.order(1)),("后移",lambda:self.order(-1)),("复制对象",self.duplicate_selected),("复制 Ctrl+C",self.copy_selected),("粘贴 Ctrl+V",self.paste_selected),("删除 Delete",self.delete_selected),("对齐/等距…",self.layout_dialog)))
        menu("外观 ▾",(("填充",lambda:self.paint("fill")),("边框",lambda:self.paint("stroke")),("不透明度",self.opacity),("线宽",self.line_width),("字体",self.font_family),("重建渐变…",self.reconstruct_gradient),("渐变色标…",self.gradient_editor),("渐变候选…",self.gradient_candidates)))
        menu("精修 ▾",(("区域复刻并原位替换…",self.region_first_replace),("局部重建…",self.rebuild_region),("清除选区",self.clear_region),("质量分析…",self.open_quality),("空间拆分…",self.spatial_split),("简化路径…",self.simplify_paths),("曲线拟合…",self.fit_curves),("区域候选",self.select_region_candidates),("轮廓套索…",self.lasso_candidates),("轮廓提取独立科研对象…",self.extract_scientific_object),("切分选中路径…",self.cut_lasso),("矢量橡皮擦（所选路径）…",self.erase_lasso),("自由笔刷橡皮擦…",self.erase_brush),("局部背景修补…",self.patch_background),("吸管背景修补…",self.patch_background_sampled),("双点吸管渐变修补…",lambda:self.patch_background_sampled(gradient=True)),("导入AI候选…",self.import_proposals),("AI定位…",self.request_proposals)))
        menu("科研组件 ▾",(("连续框选追加对象…",self.region_append),("框选文字 → 原生 Text…",self.region_live_text),("点选曲线/折线箭头…",self.region_guided_connector),("框选几何图形拟合…",self.region_shape_dialog),("框选连接符拟合…",lambda:self.connector_dialog(suggest=True)),("箭头/抑制符号…",self.connector_dialog),("生物组件…",self.bio_component_dialog),("动态连接…",self.bio_link_dialog),("SMILES…",self.chemical_dialog),("素材署名清单…",self.export_attribution)))
        ttk.Button(bar,text="素材库…",command=self.toggle_assets).pack(side="left",padx=3)

        nav=ttk.Frame(w,padding=(12,3));nav.pack(fill="x")
        self.direct_pick=tk.BooleanVar(w,True)
        self.deep_pick=tk.BooleanVar(w,False)
        self.object_scope=None
        self.scope_text=tk.StringVar(w,"整图对象")
        self.snap_grid=tk.BooleanVar(w,False);self.grid_step=10.
        self.smart_snap=tk.BooleanVar(w,False)
        self.guide_targets=[];self.guide_lines=(None,None)
        self.pan_offsets=[(0.,0.),(0.,0.)];self.pan_drag=None
        for label,var,fn in (("叠加原图",self.overlay,self.draw),("路径锚点",self.anchor_mode,self.selection_box),("直接选择",self.direct_pick,None),("网格吸附",self.snap_grid,None),("智能参考线",self.smart_snap,None)):
            ttk.Checkbutton(nav,text=label,variable=var,command=fn).pack(side="left",padx=3)
        ttk.Checkbutton(nav,text="组内路径",variable=self.deep_pick).pack(side="left",padx=3)
        ttk.Button(nav,text="网格…",command=self.grid_dialog).pack(side="left",padx=2)
        ttk.Button(nav,text="适合窗口",command=self.reset_view).pack(side="left",padx=2)
        ttk.Label(nav,text="缩放").pack(side="left",padx=4)
        ttk.Scale(nav,from_=.5,to=3,variable=self.zoom,command=lambda _:self.draw(),length=105).pack(side="left")
        sets=ttk.Frame(w,padding=(12,3,12,8));sets.pack(fill="x")
        ttk.Label(sets,textvariable=self.scope_text,style="Muted.TLabel").pack(side="left",padx=4)
        ttk.Button(sets,text="进入对象",command=self.enter_object_scope).pack(side="left",padx=2)
        ttk.Button(sets,text="返回上层",command=self.leave_object_scope).pack(side="left",padx=2)
        ttk.Label(sets,text="对象集合",style="Muted.TLabel").pack(side="left")
        self.set_name=tk.StringVar(w)
        self.set_picker=ttk.Combobox(sets,textvariable=self.set_name,state="readonly",width=20);self.set_picker.pack(side="left",padx=6)
        for title,fn in (("命名集合…",self.create_set),("选中集合",self.select_set),("解除集合",self.remove_set)):
            ttk.Button(sets,text=title,command=fn).pack(side="left",padx=2)
        self.region_info=tk.StringVar(w,"在左侧原图拖动框选区域")
        ttk.Label(sets,textvariable=self.region_info,style="Muted.TLabel",wraplength=320).pack(side="right",padx=6)
        self.panes=panes=ttk.Panedwindow(w,orient="horizontal");panes.pack(fill="both",expand=True,padx=6)
        self.views=[]
        compare=ttk.Frame(panes,width=260);panes.add(compare,weight=1)
        ttk.Label(compare,text="参考图",style="CardTitle.TLabel").pack(anchor="w",pady=(4,7))
        ttk.Label(compare,text="原图（拖动框选局部）").pack(anchor="w")
        ttk.Button(compare,text="框选后拆分局部路径",command=self.split_selected_region).pack(fill="x",pady=3)
        source_canvas=tk.Canvas(compare,bg=theme.CANVAS,highlightthickness=0,height=220)
        source_canvas.pack(fill="both",expand=True)
        source_canvas.bind("<Configure>",lambda _:self.draw())
        self.views.append(source_canvas)
        ttk.Label(compare,text="复刻图预览").pack(anchor="w")
        self.compare_canvas=tk.Canvas(compare,bg=theme.CANVAS,highlightthickness=0,height=220)
        self.compare_canvas.pack(fill="both",expand=True)
        self.compare_canvas.bind("<Configure>",lambda _:self.draw())

        edit_pane=ttk.Frame(panes,width=620);panes.add(edit_pane,weight=4)
        ttk.Label(edit_pane,text="编辑画布",style="CardTitle.TLabel").pack(anchor="w",pady=(4,7))
        edit_canvas=tk.Canvas(edit_pane,bg=theme.CANVAS,highlightthickness=0)
        edit_canvas.pack(fill="both",expand=True);edit_canvas.bind("<Configure>",lambda _:self.draw());self.views.append(edit_canvas)
        right_tabs=ttk.Notebook(panes,width=365);panes.add(right_tabs,weight=1)
        panel=ttk.Frame(right_tabs);right_tabs.add(panel,text="对象图层")
        self.object_summary=tk.StringVar(w)
        ttk.Label(panel,textvariable=self.object_summary,wraplength=270).pack(anchor="w",pady=3)
        self.tree=ttk.Treeview(panel,show="tree",selectmode="extended")
        scroll=ttk.Scrollbar(panel,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",self.select)
        from .text_table_ui import TextTable
        self.text_table=TextTable(right_tabs,self);right_tabs.add(self.text_table.frame,text="文字属性")
        properties=ttk.Frame(right_tabs,padding=10);right_tabs.add(properties,text="对象属性")
        self.property_text=tk.StringVar(w,"在对象图层中选择对象，或在中间画布上点击对象。")
        ttk.Label(properties,textvariable=self.property_text,justify="left",anchor="nw",wraplength=260).pack(fill="x",anchor="nw")
        ttk.Separator(properties).pack(fill="x",pady=8)
        ttk.Label(properties,text="编辑所选对象属性").pack(anchor="w",pady=(0,4))
        for label,command in (("填充色…",lambda:self.paint("fill")),("描边色…",lambda:self.paint("stroke")),
                              ("不透明度…",self.opacity),("线宽…",self.line_width),("字体…",self.font_family)):
            ttk.Button(properties,text=label,command=command).pack(fill="x",pady=2)
        self.right_tabs=right_tabs
        def initial_layout():
            if not panes.winfo_exists() or len(panes.panes())!=3:return
            width=panes.winfo_width()
            if width>=700:
                left=min(280,max(180,round(width*.20)))
                right=min(400,max(320,round(width*.29)))
                panes.sashpos(0,left);panes.sashpos(1,width-right)
        w.after_idle(initial_layout)
        self.views[0].bind("<ButtonPress-1>",self.region_press)
        self.views[0].bind("<B1-Motion>",self.region_motion)
        self.views[0].bind("<ButtonRelease-1>",self.region_release)
        self.views[1].bind("<ButtonPress-1>",self.press)
        self.views[1].bind("<B1-Motion>",self.transform_motion)
        self.views[1].bind("<ButtonRelease-1>",self.release)
        for i,canvas in enumerate(self.views):
            canvas.bind("<ButtonPress-2>",lambda e,j=i:self.pan_start(e,j))
            canvas.bind("<B2-Motion>",self.pan_move)
            canvas.bind("<ButtonRelease-2>",self.pan_end)
            canvas.bind("<MouseWheel>",lambda e,j=i:self.wheel_zoom(e,j))
            canvas.bind("<Button-4>",lambda e,j=i:self.wheel_zoom(e,j))
            canvas.bind("<Button-5>",lambda e,j=i:self.wheel_zoom(e,j))
        for widget in (self.views[1],self.tree):
            widget.bind("<Control-c>",lambda _:self.copy_selected())
            widget.bind("<Control-v>",lambda _:self.paste_selected())
            widget.bind("<Delete>",lambda _:self.delete_selected())
            for key,dx,dy in (("Left",-1,0),("Right",1,0),("Up",0,-1),("Down",0,1)):
                widget.bind("<"+key+">",lambda e,x=dx,y=dy:self.nudge(e,x,y))
                widget.bind("<Shift-"+key+">",lambda e,x=dx,y=dy:self.nudge(e,10*x,10*y))
        ttk.Label(w,textvariable=self.status,wraplength=1000,padding=6).pack(fill="x")
        w.bind("<Control-z>",lambda _:self.undo());w.bind("<Control-y>",lambda _:self.redo())
        w.bind("<Escape>",self.cancel_transform,add="+")
        self.refresh_tree();w.grab_set()
        if blank:self.toggle_assets()

    def toggle_assets(self):
        if self.asset_panel is not None:
            if str(self.asset_panel.frame) in self.panes.panes():self.panes.forget(self.asset_panel.frame)
            else:self.panes.insert(0,self.asset_panel.frame,weight=1)
            return
        try:
            from .asset_panel import AssetPanel
            self.asset_panel=AssetPanel(self.panes,self,self.asset_library)
            self.panes.insert(0,self.asset_panel.frame,weight=1)
        except Exception as exc:self.status.set("素材库未打开："+str(exc))

    def insert_asset(self,data,center=None,*,sources=None):
        vx,vy,w,h=self.doc.viewbox
        cx,cy=center or (vx+w/2,vy+h/2)
        if not(vx<=cx<=vx+w and vy<=cy<=vy+h):raise ValueError("Drop inside the canvas")
        size=min(w,h)*.24
        x=max(vx,min(cx-size/2,vx+w-size));y=max(vy,min(cy-size/2,vy+h-size))
        key=self.doc.add_asset(data,(x,y,x+size,y+size),sources=sources)
        self.preview=self.doc.preview();self.refresh_tree()
        self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
        self.status.set("已插入原生矢量组合，可移动、缩放、展开子对象及撤销。")
        return key

    def replace_local_svg(self):
        if len(self.tree.selection())!=1:
            self.status.set("请先选择一个独立科研对象。");return
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("SVG 素材","*.svg")])
        if not path:return
        try:
            from .asset_svg import MAX_ASSET
            with Path(path).open("rb") as stream:data=stream.read(MAX_ASSET+1)
            if not messagebox.askyesno("本地素材许可","确认你有权使用或修改此 SVG；许可待核实的素材仅用于草稿。继续预览？",parent=self.window):return
            self.replace_asset(data,sources=[{"provenance":"Local SVG: "+Path(path).name[:180],"license":"Unknown; user must verify"}])
        except Exception as exc:self.status.set("未替换："+str(exc))

    def replace_asset(self,data,*,sources=None):
        keys=self.tree.selection()
        if len(keys)!=1:raise ValueError("请先选择一个独立科研对象。")
        proposal=self.doc.preview_asset_replacement(keys[0],data,sources=sources)
        dlg=tk.Toplevel(self.window);dlg.title("局部素材替换预览");dlg.transient(self.window)
        prior=self.window.grab_current()
        pane=ttk.Frame(dlg,padding=10);pane.pack(fill="both",expand=True)
        photos=[]
        vx,vy,w,h=self.doc.viewbox;x,y,X,Y=proposal["box"]
        a=proposal["before"];sx,sy=a.width/w,a.height/h
        pad=12
        crop=(max(0,int((x-vx)*sx)-pad),max(0,int((y-vy)*sy)-pad),min(a.width,int((X-vx)*sx)+pad+1),min(a.height,int((Y-vy)*sy)+pad+1))
        for col,(label,image) in enumerate((("替换前",proposal["before"]),("替换后",proposal["after"]))):
            image=white(image.crop(crop));image.thumbnail((360,300),Image.Resampling.LANCZOS)
            photo=ImageTk.PhotoImage(image,master=dlg);photos.append(photo)
            ttk.Label(pane,text=label).grid(row=0,column=col)
            ttk.Label(pane,image=photo).grid(row=1,column=col,padx=5,pady=5)
        dlg.photos=photos
        ttk.Label(pane,text="仅替换你选中的完整对象。原对象保留为隐藏对象，画布其他像素经过检查；不自动补全遮挡背景或判断生物学含义。",wraplength=620).grid(row=2,column=0,columnspan=2,pady=5)
        def close():
            dlg.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def apply():
            try:key=self.doc.apply_asset_replacement(proposal)
            except Exception as exc:messagebox.showerror("未替换",str(exc),parent=dlg);return
            close();self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
            self.status.set("替换已应用，旧对象保留为隐藏对象，可撤销。请核对科学含义。")
        ttk.Button(pane,text="取消",command=close).grid(row=3,column=0,pady=6)
        ttk.Button(pane,text="确认替换",command=apply).grid(row=3,column=1,pady=6)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def open_text_restore(self):
        if self.text_restore_dialog is not None and self.text_restore_dialog.window.winfo_exists():
            self.text_restore_dialog.window.lift();return
        if self.blank:
            messagebox.showinfo("需要参考图","请通过“打开已有 SVG”同时加载对齐的原始图。路径化旧字不能直接作为文字编辑。",parent=self.window);return
        if not messagebox.askyesno("恢复原生文字","从参考图 OCR 识别后校对文字；可尝试保留现有平坦 SVG 底稿的局部回填，也可重新矢量化生成新图。不会覆盖当前编辑，需核对两张图。仅处理科研示意图。继续？",parent=self.window):return
        try:
            from .ocr_dialog import OCRDialog
            from .runtime_settings import load,status
            values=load();ready=status(values)
            with TemporaryDirectory() as tmp:
                p=Path(tmp)/"reference.png";self.original.save(p)
                engine="cell-precision-64" if ready["cell"] and any(n.get("data-structure-kind")=="color_cluster" for n in self.doc.nodes.values()) else "free-svg"
                self.text_restore_dialog=OCRDialog(self.window,p,self.original,"fidelity",engine=engine,
                    cell_checkout=values.get("cell_checkout"),cell_python=values.get("cell_python"),
                    free_checkout=values.get("free_checkout"),free_home=values.get("free_home"),copy_source=True,base_svg=xml(self.doc.root))
            self.text_restore_dialog.window.grab_set()
        except Exception as exc:messagebox.showerror("无法启动 OCR",str(exc)[:400],parent=self.window)

    def replace_outlined_text(self,*,content=None,format_hint=None):
        keys=tuple(self.tree.selection())
        if not self.region or not 1<=len(keys)<=32:
            self.status.set("在左图框选旧字区域，再选中1–32条旧字矢量路径；共享路径可局部擦除。");return
        from tkinter import colorchooser
        from .manual_text_replace import propose,apply
        if content is None:content=simpledialog.askstring("局部换字","输入正确科研标签（例如 NF-κB、HIF-1α、Ca²⁺）",parent=self.window)
        if not content:return
        if format_hint is not None:family,color,weight=format_hint
        else:
            family=simpledialog.askstring("字体","本机字体名称",initialvalue="Arial",parent=self.window)
            if not family:return
            initial=self.doc.nodes[keys[0]].get("fill","#222222")
            import re
            if not re.fullmatch(r"#[0-9a-fA-F]{6}",initial):initial="#222222"
            color=colorchooser.askcolor(initialcolor=initial,parent=self.window,title="新文字颜色")[1]
            if not color:return
            weight="bold" if messagebox.askyesno("文字字重","新文字使用粗体？",parent=self.window) else "normal"
        try:proposal=propose(self.doc,keys,self.region,content,family=family,color=color,weight=weight)
        except Exception as exc:self.status.set("换字未完成："+str(exc));return
        dlg=tk.Toplevel(self.window);dlg.title("局部换字：核对旧字清除和新文字");dlg.transient(self.window)
        prior=self.window.grab_current();pane=ttk.Frame(dlg,padding=10);pane.pack()
        photos=[]
        for col,(label,im) in enumerate((("原始文字",proposal["before"]),("清除旧字",proposal["cleared"]),("新原生文字",proposal["after"]))):
            x,y,X,Y=proposal["box"];crop=im.crop((max(0,x-8),max(0,y-8),min(im.width,X+8),min(im.height,Y+8)))
            scale=min(5.,260/crop.width,220/crop.height)
            crop=crop.resize((max(1,round(crop.width*scale)),max(1,round(crop.height*scale))),Image.Resampling.LANCZOS)
            photo=ImageTk.PhotoImage(white(crop),master=dlg);photos.append(photo)
            ttk.Label(pane,text=label).grid(row=0,column=col)
            ttk.Label(pane,image=photo).grid(row=1,column=col,padx=5,pady=6)
        dlg.photos=photos
        ttk.Label(pane,text=f"新文字自动适配字号 {proposal['font_size']:.2f}，框外像素变化 0。请确认旧字已清除且没有误删附近结构。",wraplength=740).grid(row=2,column=0,columnspan=3,pady=6)
        def close():
            dlg.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def accept():
            try:key=apply(self.doc,proposal,confirmed=True)
            except Exception as exc:messagebox.showerror("未换字",str(exc),parent=dlg);return
            close();self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
            self.status.set("已替换为原生文字，可直接修改文字属性或 Ctrl+Z 撤销。")
        ttk.Button(pane,text="取消",command=close).grid(row=3,column=0)
        ttk.Button(pane,text="确认换字",command=accept).grid(row=3,column=2)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def new_text(self):
        content=simpledialog.askstring("新建文字","输入科研标签（单行）",parent=self.window)
        if not content:return
        vx,vy,w,h=self.doc.viewbox
        size=simpledialog.askfloat("字号","SVG 画布单位",initialvalue=max(8,min(48,h*.03)),minvalue=4,maxvalue=512,parent=self.window)
        if size is None:return
        try:
            key=self.doc.add_text(content,vx+w*.3,vy+h*.5,size=size)
            self.preview=self.doc.preview();self.refresh_tree();self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
        except Exception as exc:self.status.set(str(exc))

    def refresh_tree(self):
        selected=tuple(self.tree.selection()) or ((self.selected,) if self.selected else ())
        if self.object_scope not in self.doc.nodes:
            self.object_scope=None;self.scope_text.set("整图对象")
        self.tree.delete(*self.tree.get_children())
        for key,node in self.doc.nodes.items():
            parent=self.doc.parents[node].get("id","")
            parent=parent if self.tree.exists(parent) else ""
            suffix=" [隐藏]" if node.get("display")=="none" else ""
            if self.doc.is_locked(key):suffix+=" [锁定]"
            if node.get("data-vs-object-set"):suffix+=" ["+node.get("data-vs-object-set")+"]"
            if node.get("data-vs-bio-component"):suffix+=" [生物组件]"
            if node.get("data-vs-link-start"):suffix+=" [动态连接]"
            content=(node.text or "")[:25] if tag(node)=="text" else ""
            name=node.get("data-name") or key
            self.tree.insert(parent,"end",iid=key,text=f"{tag(node)} {name} {content}{suffix}",open=False)
        kept=tuple(k for k in selected if k in self.doc.nodes)
        self.selected_keys=kept;self.selected=kept[0] if kept else None
        if kept:self.tree.selection_set(kept);self.tree.see(kept[0])
        else:self.box=None
        names=list(self.doc.object_sets())
        self.set_picker.configure(values=names)
        if self.set_name.get() not in names:self.set_name.set(names[0] if names else "")
        self.text_table.refresh()
        from .text_table import native_rows
        rows=native_rows(self.doc);texts=len(rows);editable=sum(r["editable"] and not r["hidden"] for r in rows)
        self.object_summary.set(f"{len(self.doc.nodes)} 个矢量对象 · {editable}/{texts} 条可见可编辑原生文字"+("；旧字为路径，请使用 OCR 恢复文字。" if not texts and not self.blank else "；路径化旧字不计入文字数。" if not self.blank else ""))
        self.sync_properties()

    def select(self,_event=None):
        rows=self.tree.selection()
        key=rows[0] if rows else None
        if rows==self.selected_keys:return
        self.selected_keys=rows
        self.selected=key
        self.selection_box()
        self.text_table.sync_selection()
        self.sync_properties()

    def sync_properties(self):
        keys=tuple(self.tree.selection())
        if not keys:
            self.property_text.set("在对象图层中选择对象，或在中间画布上点击对象。")
            return
        if len(keys)>1:
            self.property_text.set(f"已选中 {len(keys)} 个对象。颜色、透明度和线宽操作会应用到全部所选对象。")
            return
        key=keys[0];node=self.doc.nodes.get(key)
        if node is None:return
        from .region_candidates import bounds
        box=bounds(node)
        rows=[f"对象 ID：{key}",f"类型：{tag(node)}"]
        if box:
            x,y,X,Y=box
            rows.append(f"边界：x={x:.1f}, y={y:.1f}, 宽={X-x:.1f}, 高={Y-y:.1f}")
        for name,label in (("fill","填充"),("stroke","描边"),("stroke-width","线宽"),("opacity","不透明度"),("font-family","字体"),("font-size","字号")):
            value=node.get(name)
            if value is not None:rows.append(f"{label}：{value}")
        rows.append("状态："+("已锁定" if self.doc.is_locked(key) else "可编辑"))
        self.property_text.set("\n".join(rows))

    def selection_box(self):
        try:self.box=self.doc.visible_box_many(self.tree.selection(),self.preview)
        except Exception as exc:self.box=None;self.status.set(f"选区预览失败：{exc}")
        self.points=[]
        if self.anchor_mode.get() and len(self.tree.selection())==1 and self.selected and not self.doc.is_locked(self.selected):
            try:
                points=self.doc.path_points(self.selected)
                if len(points)>2000:raise ValueError("路径点过多；请选择较小的独立路径")
                self.points=points
            except Exception as exc:self.status.set(f"路径锚点不可编辑：{exc}")
        self.draw()

    def draw(self):
        for i,c in enumerate(self.views):
            c.delete("all")
            im=self.original if i==0 else self.preview
            if i==1 and self.overlay.get():
                im=Image.blend(white(self.original.resize(im.size)),white(im),.5).convert("RGBA")
            im=white(im)
            fit=max(.01,min((c.winfo_width()-12)/im.width,(c.winfo_height()-12)/im.height))
            s=min(fit*self.zoom.get(),4096/max(im.size))
            size=(max(1,round(im.width*s)),max(1,round(im.height*s)))
            shown=im.resize(size,Image.Resampling.LANCZOS)
            ox,oy=self.pan_offsets[i]
            x=(c.winfo_width()-size[0])/2+ox;y=(c.winfo_height()-size[1])/2+oy
            self.photos[i]=ImageTk.PhotoImage(shown,master=self.window)
            c.create_image(x,y,image=self.photos[i],anchor="nw")
            if i==0:
                sx,sy=size[0]/self.original.width,size[1]/self.original.height
                self.source_mapping=(x,y,sx,sy)
                if self.region:
                    a,b,d,f=self.region
                    c.create_rectangle(x+a*sx,y+b*sy,x+d*sx,y+f*sy,
                                       outline="#e07b18",width=2,dash=(4,3),tags="repair-region")
            if i==1:
                vx,vy,vw,vh=self.doc.viewbox
                self.mapping=(x,y,size[0]/vw,size[1]/vh)
                if self.box:
                    a,b,d,e=self.box
                    c.create_rectangle(x+(a-vx)*size[0]/vw,y+(b-vy)*size[1]/vh,
                                       x+(d-vx)*size[0]/vw,y+(e-vy)*size[1]/vh,
                                       outline="#2563eb",width=2,dash=(4,3))
                self.draw_handles(c)
                for _,_,px,py,kind in self.points:
                    xx=x+(px-vx)*size[0]/vw;yy=y+(py-vy)*size[1]/vh
                    if kind=="handle":c.create_oval(xx-3,yy-3,xx+3,yy+3,fill="#fbbf24",outline="#92400e")
                    else:c.create_rectangle(xx-3,yy-3,xx+3,yy+3,fill="white",outline="#2563eb")
        c=self.compare_canvas;c.delete("all")
        im=white(self.preview)
        fit=max(.01,min((c.winfo_width()-12)/im.width,(c.winfo_height()-12)/im.height))
        size=(max(1,round(im.width*fit)),max(1,round(im.height*fit)))
        self.compare_photo=ImageTk.PhotoImage(im.resize(size,Image.Resampling.LANCZOS),master=self.window)
        c.create_image((c.winfo_width()-size[0])/2,(c.winfo_height()-size[1])/2,
                       image=self.compare_photo,anchor="nw")

    def reset_view(self):
        self.cancel_transform();self.point_drag=None
        self.pan_offsets=[(0.,0.),(0.,0.)];self.zoom.set(1.);self.draw()

    def pan_start(self,event,index):
        self.cancel_transform();self.point_drag=None
        self.pan_drag=(index,event.x,event.y,self.pan_offsets[index])
        return "break"

    def pan_move(self,event):
        if self.pan_drag:
            i,x,y,(ox,oy)=self.pan_drag
            dx,dy=event.x-x,event.y-y
            old=self.pan_offsets[i];new=(ox+dx,oy+dy)
            self.pan_offsets[i]=new
            # Move existing preview items without rerendering SVG or raster.
            self.views[i].move("all",new[0]-old[0],new[1]-old[1])
            name="source_mapping" if i==0 else "mapping"
            m=getattr(self,name)
            if m:setattr(self,name,(m[0]+new[0]-old[0],m[1]+new[1]-old[1],m[2],m[3]))
            if i==1:self.handle_points={k:(p[0]+new[0]-old[0],p[1]+new[1]-old[1]) for k,p in self.handle_points.items()}
        return "break"

    def pan_end(self,event):
        self.pan_drag=None
        self.draw()
        return "break"

    def wheel_zoom(self,event,index):
        if self.pan_drag:return "break"
        self.cancel_transform();self.point_drag=None
        direction=1 if getattr(event,"num",0)==4 or getattr(event,"delta",0)>0 else -1
        canvas=self.views[index]
        mapping=self.source_mapping if index==0 else self.mapping
        if not mapping:return "break"
        im=self.original if index==0 else self.preview
        dimensions=im.size if index==0 else self.doc.viewbox[2:]
        old_size=(mapping[2]*dimensions[0],mapping[3]*dimensions[1])
        z=max(.5,min(3.,self.zoom.get()*1.15**direction))
        fit=max(.01,min((canvas.winfo_width()-12)/im.width,(canvas.winfo_height()-12)/im.height))
        factor=min(fit*z,4096/max(im.size))
        new_size=tuple(max(1,round(v*factor)) for v in im.size)
        from .smart_guides import zoom_anchor
        self.pan_offsets[index]=zoom_anchor(mapping[:2],old_size,new_size,(canvas.winfo_width()/2,canvas.winfo_height()/2),(event.x,event.y),self.pan_offsets[index])
        self.zoom.set(z);self.draw()
        return "break"

    def prepare_guides(self,keys):
        self.guide_targets=[];self.guide_lines=(None,None)
        if self.smart_snap.get() and self.box:
            try:
                from .smart_guides import candidates
                self.guide_targets=candidates(self.doc,keys,self.preview.size)
            except Exception as exc:self.status.set("智能参考线不可用："+str(exc))

    def screen_point(self,point):
        x,y,sx,sy=self.mapping;vx,vy,_,_=self.doc.viewbox
        return x+(point[0]-vx)*sx,y+(point[1]-vy)*sy

    def world_point(self,x,y,mapping=None):
        a,b,sx,sy=mapping or self.mapping;vx,vy,_,_=self.doc.viewbox
        return vx+(x-a)/sx,vy+(y-b)/sy

    def draw_handles(self,canvas):
        self.handle_points={}
        if not self.box or self.anchor_mode.get() or not self.mapping:return
        keys=self.tree.selection()
        if not keys:return
        try:
            for key in keys:self.doc.require_editable(key)
        except (ValueError,KeyError):return
        from .transform_handles import positions
        points={k:self.screen_point(p) for k,p in positions(self.box).items()}
        # Avoid overlapping handles on very small objects; zoom first.
        a,b=points["nw"];A,B=points["se"]
        if min(A-a,B-b)<20:return
        cx,cy=points["n"];points["rotate"]=(cx,cy-24)
        canvas.create_line(cx,cy,cx,cy-24,fill="#2563eb",tags="transform-handles")
        for key,(x,y) in points.items():
            if key=="rotate":canvas.create_oval(x-5,y-5,x+5,y+5,fill="white",outline="#2563eb",width=2,tags="transform-handles")
            else:canvas.create_rectangle(x-3,y-3,x+3,y+3,fill="white",outline="#2563eb",tags="transform-handles")
        self.handle_points=points

    def handle_params(self,event):
        from .transform_handles import resize,rotate
        mode,box,start,mapping,keys,state=self.handle_drag
        end=self.world_point(event.x,event.y,mapping)
        if mode=="rotate":return rotate(box,start,end,bool(event.state&1))
        return resize(box,mode,end[0]-start[0],end[1]-start[1],bool(event.state&1))

    def transform_motion(self,event):
        if not self.handle_drag:
            if self.drag and self.box:
                x,y,sx,sy,keys=self.drag
                dx,dy=self.drag_delta(event,x,y,sx,sy)
                a,b,A,B=self.box;left,top=self.screen_point((a+dx,b+dy));right,bottom=self.screen_point((A+dx,B+dy))
                canvas=self.views[1];canvas.delete("transform-ghost")
                canvas.create_rectangle(left,top,right,bottom,outline="#2563eb",width=2,dash=(5,3),tags="transform-ghost")
                gx,gy=self.guide_lines
                if gx is not None:
                    px,_=self.screen_point((gx,0));canvas.create_line(px,0,px,canvas.winfo_height(),fill="#0d9488",dash=(4,3),tags="transform-ghost")
                if gy is not None:
                    _,py=self.screen_point((0,gy));canvas.create_line(0,py,canvas.winfo_width(),py,fill="#0d9488",dash=(4,3),tags="transform-ghost")
                self.status.set(f"移动预览 Δx={dx:.1f}, Δy={dy:.1f}")
            return
        canvas=self.views[1];canvas.delete("transform-ghost")
        try:
            from .transform_handles import outline
            mode,box,_,mapping,keys,state=self.handle_drag
            if mapping!=self.mapping or keys!=tuple(self.tree.selection()):self.cancel_transform();return
            params=self.handle_params(event)
            pts=[coord for p in outline(box,params) for coord in self.screen_point(p)]
            canvas.create_polygon(*pts,fill="",outline="#2563eb",width=2,dash=(5,3),tags="transform-ghost")
            if mode=="rotate":self.status.set(f"旋转预览 {params['angle']:.1f}°；Shift 以 15° 为步长")
            else:self.status.set(f"缩放预览 {params['sx']*100:.1f}% × {params['sy']*100:.1f}%；Shift 等比例")
        except (ValueError,ArithmeticError) as exc:self.status.set(str(exc))

    def cancel_transform(self,event=None):
        if self.handle_drag or self.drag:
            self.handle_drag=None;self.drag=None
            self.views[1].delete("transform-ghost")
            self.status.set("已取消变换，原 SVG 未修改。")
            return "break"

    def execute(self,fn):
        try:
            fn()
            self.preview=self.doc.preview()
            self.refresh_tree();self.selection_box()
            self.status.set("已更新真实 SVG；保存新文件才会写出修改。")
        except Exception as exc:self.status.set(f"操作未完成：{exc}")

    def press(self,event):
        self.views[1].focus_set()
        self.cancel_transform()
        self.drag=None;self.point_drag=None
        if self.anchor_mode.get():
            if self.selected and self.doc.is_locked(self.selected):
                self.status.set("对象已锁定，请先解锁。");return
            if not self.mapping or not self.points:return
            x,y,sx,sy=self.mapping;vx,vy,_,_=self.doc.viewbox
            nearest=min(self.points,key=lambda p:(x+(p[2]-vx)*sx-event.x)**2+(y+(p[3]-vy)*sy-event.y)**2)
            i,j,px,py,_=nearest
            if (x+(px-vx)*sx-event.x)**2+(y+(py-vy)*sy-event.y)**2<=64:
                self.point_drag=(self.selected,i,j,event.x,event.y,px,py,sx,sy)
            return
        if self.handle_points and self.box and self.mapping:
            near=min(self.handle_points,key=lambda k:(self.handle_points[k][0]-event.x)**2+(self.handle_points[k][1]-event.y)**2)
            hx,hy=self.handle_points[near]
            if (hx-event.x)**2+(hy-event.y)**2<=49:
                keys=tuple(self.tree.selection())
                try:
                    for key in keys:self.doc.require_editable(key)
                except (ValueError,KeyError) as exc:self.status.set(str(exc));return
                self.handle_drag=(near,self.box,self.world_point(event.x,event.y),self.mapping,keys,xml(self.doc.root))
                return
        if self.direct_pick.get() and self.mapping:
            x,y,sx,sy=self.mapping;vx,vy,_,_=self.doc.viewbox
            from .canvas_pick import hits
            try:
                keys=hits(self.doc,vx+(event.x-x)/sx,vy+(event.y-y)/sy,self.preview.size,radius=0,deep=self.deep_pick.get(),limit=None if event.state&0x0004 else 1,scope=self.object_scope)
            except Exception as exc:
                self.status.set("直接选择未完成："+str(exc));return
            from .scientific_objects import pick_units
            units=pick_units(self.doc,keys,deep=self.deep_pick.get())
            current=tuple(self.tree.selection())
            # Ctrl: cycle through overlapping painted root objects.
            # Shift: toggle the frontmost hit in the selection.
            if event.state & 0x0004 and units:
                current_set=set(current)
                active=next((i for i,u in enumerate(units) if set(u)==current_set),-1)
                chosen=units[(active+1)%len(units)]
            elif event.state & 0x0001:
                if not units:return
                target=units[0]
                chosen=tuple(k for k in current if k not in target) if set(target)<=set(current) else tuple(dict.fromkeys((*current,*target)))
            elif units:
                chosen=current if set(units[0])<=set(current) else units[0]
            else:
                chosen=()
            if chosen:self.tree.selection_set(chosen);self.tree.see(chosen[0])
            else:self.tree.selection_remove(*current)
            self.select()
            if not chosen:
                self.status.set("已清除选择。");return
            if event.state & 0x0005:
                self.status.set(f"已选择 {len(chosen)} 个对象；此处有 {len(keys)} 个命中对象。");return
            self.status.set(f"已选择 {len(chosen)} 个矢量对象；可改色或移动。复合路径可能包含多个图形片段。")
            self.drag=(event.x,event.y,sx,sy,chosen)
            self.prepare_guides(chosen)
            return
        if self.selected and self.doc.is_locked(self.selected):
            self.status.set("对象已锁定，请先解锁。");return
        if self.selected and self.box and self.mapping:
            x,y,sx,sy=self.mapping;vx,vy,_,_=self.doc.viewbox
            a,b,d,e=self.box
            if a-3<=vx+(event.x-x)/sx<=d+3 and b-3<=vy+(event.y-y)/sy<=e+3:
                self.drag=(event.x,event.y,sx,sy,tuple(self.tree.selection()))
                self.prepare_guides(self.drag[-1])

    def release(self,event):
        if self.handle_drag:
            try:
                mode,box,start,mapping,keys,state=self.handle_drag
                if mapping!=self.mapping or keys!=tuple(self.tree.selection()) or state!=xml(self.doc.root):
                    raise ValueError("选择或画布已改变，请重新拖动")
                end=self.world_point(event.x,event.y,mapping)
                if abs(end[0]-start[0])*mapping[2]+abs(end[1]-start[1])*mapping[3]<=2:
                    return
                params=self.handle_params(event)
                self.execute(lambda:self.doc.transform_many(keys,**params))
            except (ValueError,ArithmeticError) as exc:self.status.set("变换未完成："+str(exc))
            finally:
                self.handle_drag=None
                self.views[1].delete("transform-ghost")
            return
        if self.point_drag:
            key,i,j,x,y,px,py,sx,sy=self.point_drag;self.point_drag=None
            if abs(event.x-x)+abs(event.y-y)>2:
                self.execute(lambda:self.doc.move_path_point(key,i,j,px+(event.x-x)/sx,py+(event.y-y)/sy))
            return
        if self.drag:
            x,y,sx,sy,keys=self.drag;self.drag=None
            self.views[1].delete("transform-ghost")
            if abs(event.x-x)+abs(event.y-y)>2 and keys==tuple(self.tree.selection()):
                dx,dy=self.drag_delta(event,x,y,sx,sy)
                if dx or dy:self.execute(lambda:self.doc.move_many(keys,dx=dx,dy=dy))

    def grid_dialog(self):
        step=simpledialog.askfloat("网格吸附","网格间距（SVG 画布单位）",initialvalue=self.grid_step,minvalue=.5,maxvalue=1000,parent=self.window)
        if step is not None:
            self.grid_step=step;self.snap_grid.set(True)
            self.status.set(f"网格吸附已开启：间距 {step:g}。")

    def drag_delta(self,event,x,y,sx,sy):
        dx,dy=(event.x-x)/sx,(event.y-y)/sy
        self.guide_lines=(None,None)
        if self.box and not (event.state&0x0008):
            rawx,rawy=dx,dy
            if self.snap_grid.get():
                from .grid_snap import snap_delta
                dx,dy=snap_delta(self.box,dx,dy,self.doc.viewbox[:2],self.grid_step)
            if self.smart_snap.get() and self.guide_targets:
                from .smart_guides import snap
                ax,ay,gx,gy=snap(self.box,rawx,rawy,self.guide_targets,6/sx,6/sy)
                if gx is not None:dx=ax
                if gy is not None:dy=ay
                self.guide_lines=(gx,gy)
        return dx,dy

    def copy_selected(self):
        try:
            self.clipboard_snapshot=self.doc.copy_objects(self.tree.selection())
            self.paste_count=0;self.status.set("已复制原生对象至本项目剪贴板。")
        except Exception as exc:self.status.set("复制未完成："+str(exc))
        return "break"

    def paste_selected(self):
        if self.clipboard_snapshot is None:
            self.status.set("请先复制对象。");return "break"
        try:
            step=max(1,min(self.doc.viewbox[2:])*.025)
            count=self.paste_count+1
            keys=self.doc.paste_objects(self.clipboard_snapshot,step*count,step*count)
            self.paste_count=count
            self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(keys);self.tree.see(keys[0]);self.select();self.selection_box()
            self.status.set("已粘贴独立原生矢量对象，可撤销。")
        except Exception as exc:self.status.set("粘贴未完成："+str(exc))
        return "break"

    def delete_selected(self):
        keys=tuple(self.tree.selection())
        if keys:
            self.execute(lambda:self.doc.delete_objects(keys))
        return "break"

    def nudge(self,event,dx,dy):
        keys=tuple(self.tree.selection())
        if keys:self.execute(lambda:self.doc.move_many(keys,dx,dy))
        return "break"

    def duplicate_selected(self):
        keys=self.tree.selection()
        if not keys:
            self.status.set("请先选择要复制的根级对象或组合。");return
        try:
            vx,vy,w,h=self.doc.viewbox
            step=max(1,min(w,h)*.025)
            copied=self.doc.duplicate_objects(keys,step,step)
            self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(copied);self.tree.see(copied[0])
            self.select();self.selection_box()
            self.status.set("已复制原生矢量对象，保留素材来源及内部引用，可撤销。")
        except Exception as exc:self.status.set("复制未完成："+str(exc))

    def layout_dialog(self):
        from .object_layout import MODES,LABELS
        keys=self.tree.selection()
        if len(keys)<2:self.status.set("请选择至少两个独立根级对象；等间距至少三个。");return
        mode=simpledialog.askinteger("对象对齐与等间距","按独立对象的实际透明轮廓边界对齐；保留各自大小和绘制顺序。\n"+"\n".join(f"{i+1}. {label}" for i,label in enumerate(LABELS)),minvalue=1,maxvalue=len(MODES),initialvalue=1,parent=self.window)
        if mode is not None:self.execute(lambda:self.doc.layout_objects(keys,MODES[mode-1]))

    def move_dialog(self):
        keys=self.tree.selection()
        if not keys:return
        raw=simpledialog.askstring("移动","画布单位 dx,dy",parent=self.window)
        if raw:
            def action():
                dx,dy=map(float,raw.split(","));self.doc.move_many(keys,dx,dy)
            self.execute(action)

    def transform_dialog(self):
        if not self.selected or not self.box:return
        raw=simpledialog.askstring("缩放与旋转","sx,sy,角度（围绕可见区域中心）",initialvalue="1,1,0",parent=self.window)
        if raw:
            def action():
                sx,sy,angle=map(float,raw.split(","));a,b,c,d=self.box
                self.doc.transform_many(self.tree.selection(),sx=sx,sy=sy,angle=angle,pivot=((a+c)/2,(b+d)/2))
            self.execute(action)

    def paint(self,kind):
        keys=self.tree.selection()
        if not keys:return
        color=colorchooser.askcolor(parent=self.window)[1]
        if color:self.execute(lambda:self.doc.style_many(keys,**{kind:color}))

    def opacity(self):
        keys=self.tree.selection()
        if not keys:return
        value=simpledialog.askfloat("不透明度","0–1",minvalue=0,maxvalue=1,parent=self.window)
        if value is not None:self.execute(lambda:self.doc.style_many(keys,opacity=value))

    def text(self):
        if not self.selected:return
        node=self.doc.nodes[self.selected]
        if tag(node)!="text" or len(node):
            self.status.set("请选择不含复杂 tspan 的原生文字对象。");return
        from .scientific_text import TextProperties
        key=self.selected
        def apply(values):
            self.doc.style(key,**values)
            self.preview=self.doc.preview();self.refresh_tree();self.selection_box()
            self.status.set("已更新原生文字及属性，可撤销。")
        TextProperties(self.window,node,apply)

    def toggle_lock(self):
        if self.selected:
            self.execute(lambda:self.doc.lock(self.selected,self.doc.nodes[self.selected].get("data-vs-locked")!="1"))

    def line_width(self):
        keys=self.tree.selection()
        if not keys:return
        value=simpledialog.askfloat("线宽","画布单位",minvalue=0,maxvalue=1000,parent=self.window)
        if value is not None:self.execute(lambda:self.doc.style_many(keys,stroke_width=value))

    def font_family(self):
        keys=self.tree.selection()
        if not keys:return
        value=simpledialog.askstring("字体","输入已安装字体名称",parent=self.window)
        if value:self.execute(lambda:self.doc.style_many(keys,font_family=value))

    def toggle(self):
        if self.selected:self.execute(lambda:self.doc.visibility(self.selected,self.doc.nodes[self.selected].get("display")!="none"))

    def order(self,delta):
        if self.selected:self.execute(lambda:self.doc.reorder(self.selected,delta))

    def undo(self):self.execute(self.doc.undo)
    def redo(self):self.execute(self.doc.redo)

    def source_point(self,event):
        if not self.source_mapping:return None
        x,y,sx,sy=self.source_mapping
        return (max(0,min(self.original.width,round((event.x-x)/sx))),
                max(0,min(self.original.height,round((event.y-y)/sy))))

    def region_press(self,event):
        self.region_start=self.source_point(event)

    def region_motion(self,event):
        end=self.source_point(event)
        if self.region_start is None or end is None:return
        a,b=self.region_start;c,d=end
        self.region=(min(a,c),min(b,d),max(a,c),max(b,d))
        self.region_info.set("原图选区："+",".join(map(str,self.region)))
        # Update only the overlay, not the expensive preview image.
        canvas=self.views[0];canvas.delete("repair-region")
        x,y,sx,sy=self.source_mapping
        a,b,c,d=self.region
        canvas.create_rectangle(x+a*sx,y+b*sy,x+c*sx,y+d*sy,
                                outline="#e07b18",width=2,dash=(4,3),tags="repair-region")

    def region_release(self,event):
        self.region_motion(event);self.region_start=None
        if self.region and (self.region[2]-self.region[0]<16 or self.region[3]-self.region[1]<16):
            self.clear_region()

    def clear_region(self):
        self.region=None;self.region_start=None
        self.views[0].delete("repair-region")
        self.region_info.set("在左侧原图拖动框选区域")

    def bio_component_dialog(self):
        from .bio_components import DEFAULTS,LABELS,KEY,describe,insert,edit
        keys=self.tree.selection()
        key=keys[0] if len(keys)==1 and self.doc.nodes[keys[0]].get(KEY) else None
        kind="bilayer";params=DEFAULTS[kind]
        if key:
            try:self.doc.require_editable(key);kind,params=describe(self.doc.nodes[key])
            except Exception as exc:self.status.set(str(exc));return
        dlg=tk.Toplevel(self.window);dlg.title("编辑生物组件" if key else "添加生物组件");dlg.transient(self.window)
        prior=self.window.grab_current()
        pane=ttk.Frame(dlg,padding=12);pane.pack(fill="both",expand=True)
        ttk.Label(pane,text="原生矢量组件 · 参数为本地 SVG 单位；示意结构，不代表分子精确构象。",wraplength=420).pack(anchor="w")
        selected=tk.StringVar(dlg,kind)
        combo=ttk.Combobox(pane,textvariable=selected,values=list(DEFAULTS),state="disabled" if key else "readonly");combo.pack(fill="x",pady=5)
        body=ttk.Frame(pane);body.pack(fill="both",expand=True);fields={}
        labels={"length":"膜长度","spacing":"磷脂间距","head_radius":"头部半径","tail_length":"脂肪酸尾长度","curvature":"弯曲程度（可负值）","head_color":"头部颜色","tail_color":"尾部颜色","width":"宽度","height":"高度","pore":"通道孔径","color":"填充颜色","outline":"轮廓颜色","cristae":"线粒体嵴数量","membrane":"膜颜色","matrix_color":"基质颜色","diameter":"直径","cargo_count":"腔内颗粒数量","cargo_color":"颗粒颜色","pore_count":"核孔数量","nucleolus_ratio":"核仁相对大小","nucleolus_color":"核仁颜色","layers":"内质网层数","ribosomes":"核糖体数量（0为光面示意）","ribosome_color":"核糖体颜色","heavy_color":"重链颜色","light_color":"轻链颜色","secondary_color":"第二结构颜色","detail":"细节级别（0简洁，1层次化）","subunits":"亚基数","turns":"螺旋圈数","base_pairs":"碱基对示意数","bases":"碱基示意数","branches":"主突起数量","branch_length":"相对突起长度","soma_ratio":"胞体/核大小比例","ruffles":"膜褶皱数量","organelles":"细胞器数量","nucleus_color":"细胞核颜色","label":"节点名称","text_color":"文字颜色","mod_count":"修饰数量（示意）","mod_color":"修饰颜色","highlight_color":"高光颜色"}
        def rebuild(values=None):
            for child in body.winfo_children():child.destroy()
            fields.clear();k=selected.get()
            ttk.Label(body,text=LABELS[k]).grid(row=0,column=0,columnspan=2,sticky="w",pady=3)
            for i,(name,value) in enumerate((values or DEFAULTS[k]).items(),1):
                fields[name]=tk.StringVar(dlg,str(value))
                ttk.Label(body,text=labels.get(name,name)).grid(row=i,column=0,sticky="w",pady=3)
                ttk.Entry(body,textvariable=fields[name]).grid(row=i,column=1,sticky="ew",padx=5)
        combo.bind("<<ComboboxSelected>>",lambda _:rebuild());rebuild(params)
        from .bio_palette import PALETTES,preset
        palette_bar=ttk.Frame(pane);palette_bar.pack(fill="x",pady=4)
        ttk.Label(palette_bar,text="科研配色").pack(side="left")
        palette_name=tk.StringVar(dlg,"muted")
        ttk.Combobox(palette_bar,textvariable=palette_name,values=list(PALETTES),state="readonly",width=12).pack(side="left",padx=4)
        def apply_palette():
            for name,value in preset(selected.get(),palette_name.get()).items():
                if name in fields:fields[name].set(value)
        ttk.Button(palette_bar,text="应用配色",command=apply_palette).pack(side="left")
        def close():
            dlg.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def apply():
            try:
                k=selected.get()
                values={n:(v.get() if isinstance(DEFAULTS[k][n],str) else float(v.get())) for n,v in fields.items()}
                if key:new=edit(self.doc,key,values)
                else:
                    vx,vy,w,h=self.doc.viewbox;new=insert(self.doc,k,values,(vx+w/2,vy+h/2))
            except Exception as exc:messagebox.showerror("未修改",str(exc),parent=dlg);return
            close();self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(new);self.tree.see(new);self.select();self.selection_box()
            self.status.set("已保存原生生物组件；可移动、缩放、改色和撤销。手工编辑子对象后不会自动覆盖。")
        ttk.Button(pane,text="应用",command=apply).pack(pady=8)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def chemical_dialog(self):
        from tkinter import simpledialog
        from .chem_depict import insert
        smiles=simpledialog.askstring("SMILES 分子结构","输入明确的 SMILES 字符串（本地 RDKit 解析，不按名称猜测结构）。",parent=self.window)
        if not smiles:return
        try:
            vx,vy,w,h=self.doc.viewbox
            key,info=insert(self.doc,smiles.strip(),(vx+w*.32,vy+h*.32,vx+w*.68,vy+h*.68))
            self.preview=self.doc.preview();self.refresh_tree();self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
            self.status.set("已插入原生二维分子结构："+info["canonical_smiles"]+"；请核对分子身份与立体化学。")
        except Exception as exc:messagebox.showerror("分子结构未插入",str(exc),parent=self.window)

    def bio_link_dialog(self):
        from .bio_components import KEY
        from .bio_links import SIDES,is_link,insert,detach
        from .manual_connector import KINDS
        keys=self.tree.selection()
        if len(keys)==1 and is_link(self.doc.nodes[keys[0]]):
            if messagebox.askyesno("解除动态绑定","保留当前箭头为普通可编辑路径，之后不再跟随组件。解除？",parent=self.window):
                self.execute(lambda:detach(self.doc,keys[0]))
            return
        if len(keys)!=2 or not all(self.doc.nodes[k].get(KEY) for k in keys):
            self.status.set("请选择两个完整生物组件；选择一个动态箭头可解除绑定。");return
        dlg=tk.Toplevel(self.window);dlg.title("动态生物连接符");dlg.transient(self.window)
        prior=self.window.grab_current()
        pane=ttk.Frame(dlg,padding=12);pane.pack(fill="both",expand=True)
        ttk.Label(pane,text="锚点对应组件局部包围框；箭头/抑制关系由你指定，不自动推断。",wraplength=420).grid(row=0,column=0,columnspan=2,sticky="w")
        fields={}
        for i,(name,label,value,options) in enumerate((
            ("start","起始组件",keys[0],keys),("end","目标组件",keys[1],keys),
            ("start_side","起点锚位","right",SIDES),("end_side","终点锚位","left",SIDES),
            ("kind","连接类型","arrow",KINDS),("gap","边缘间距","4",None),
            ("color","线色","#333333",None),("width","线宽","2",None),("head","符号大小","10",None)),1):
            fields[name]=tk.StringVar(dlg,value)
            ttk.Label(pane,text=label).grid(row=i,column=0,sticky="w",pady=2)
            widget=ttk.Combobox(pane,textvariable=fields[name],values=options,state="readonly") if options else ttk.Entry(pane,textvariable=fields[name])
            widget.grid(row=i,column=1,sticky="ew",padx=6)
        def close():
            dlg.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def apply():
            try:
                values={k:v.get() for k,v in fields.items()}
                for k in ("gap","width","head"):values[k]=float(values[k])
                new=insert(self.doc,**values)
            except Exception as exc:messagebox.showerror("未修改",str(exc),parent=dlg);return
            close();self.preview=self.doc.preview();self.refresh_tree();self.tree.selection_set(new);self.tree.see(new);self.select();self.selection_box()
            self.status.set("已建立动态连接；移动或修改组件参数后自动更新。")
        ttk.Button(pane,text="建立连接",command=apply).grid(row=10,column=0,columnspan=2,pady=8)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def mixed_added(self,key):
        self.preview=self.doc.preview();self.refresh_tree();self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
        self.status.set("已追加原生对象；可独立编辑、撤销或继续框选。")

    def region_live_text(self):
        if self.blank or not self.region or tuple(self.doc.viewbox)!=(0,0,*self.original.size):
            self.status.set("请在左侧原图框选一个文字标签。");return
        from .mixed_dialogs import text_dialog
        text_dialog(self)

    def region_guided_connector(self):
        if self.blank or not self.region or tuple(self.doc.viewbox)!=(0,0,*self.original.size):
            self.status.set("请在左侧框选连接符区域。");return
        from .mixed_dialogs import guided_dialog
        guided_dialog(self)

    def region_append(self):
        if self.blank or tuple(self.doc.viewbox)!=(0,0,*self.original.size):
            self.status.set("需保留对齐的原图。");return
        if self.region_add_dialog is not None and self.region_add_dialog.window.winfo_exists():
            self.region_add_dialog.window.lift();return
        try:
            import os
            from .runtime_settings import load
            from .cell_engine import LocalCellRuntime
            from .region_trace_dialog import RegionTraceDialog
            from .mixed_reconstruction import add_region
            values=load()
            paths=self.region_runtime_paths or (values.get("cell_checkout") or os.environ.get("VECTORSTUDIO_CELL_CHECKOUT"),values.get("cell_python") or os.environ.get("VECTORSTUDIO_CELL_PYTHON"))
            if not all(paths):raise ValueError("请配置 Cell64 运行环境")
            runtime=LocalCellRuntime(*paths)
            def add(result):
                key=add_region(self.doc,self.original,result,confirmed=True)
                self.mixed_added(key);return True
            self.region_add_dialog=RegionTraceDialog(self.window,self.original,runtime,None,on_add=add,initial_box=self.region)
        except Exception as exc:self.status.set(str(exc)[:300])

    def region_shape_dialog(self):
        if self.blank or not self.region or tuple(self.doc.viewbox)!=(0,0,*self.original.size):
            self.status.set("请在左侧原图框选单个纯色矩形、圆形或椭圆，留出背景边缘。");return
        from .region_shape import suggest_shape,insert_shape
        try:q=suggest_shape(self.original,tuple(self.region))
        except Exception as exc:self.status.set("几何拟合未完成："+str(exc)[:300]);return
        dlg=tk.Toplevel(self.window);dlg.title("核对原生几何图形");dlg.transient(self.window)
        prior=self.window.grab_current();pane=ttk.Frame(dlg,padding=12);pane.pack()
        photos=[]
        for i,(label,im) in enumerate((("原图选区",self.original.crop(q["box"])),("拟合原生图形",q["preview"]))):
            im=white(im.copy());im.thumbnail((340,260),Image.Resampling.LANCZOS)
            photo=ImageTk.PhotoImage(im,master=dlg);photos.append(photo)
            ttk.Label(pane,text=label).grid(row=0,column=i);ttk.Label(pane,image=photo).grid(row=1,column=i,padx=6,pady=6)
        dlg.photos=photos;state=xml(self.doc.root)
        ttk.Label(pane,text=f"拟合 {q['kind']}；二值轮廓 IoU {q['mask_iou']:.3f}。仅新增原生图形，不删除旧路径。请核对外观。",wraplength=650).grid(row=2,column=0,columnspan=2)
        def close():
            dlg.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def approve():
            try:
                if xml(self.doc.root)!=state:raise ValueError("画布已改变，请重新拟合")
                key=insert_shape(self.doc,self.original,q,confirmed=True)
            except Exception as exc:messagebox.showerror("未添加",str(exc)[:400],parent=dlg);return
            close();self.preview=self.doc.preview();self.refresh_tree();self.tree.selection_set(key);self.tree.see(key);self.select()
            self.status.set("已新增原生几何图形，可编辑并撤销。")
        ttk.Button(pane,text="取消",command=close).grid(row=3,column=0,pady=8)
        ttk.Button(pane,text="确认添加",command=approve).grid(row=3,column=1,pady=8)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def connector_dialog(self,*,suggest=False):
        from .manual_connector import KINDS
        keys=self.tree.selection()
        key=keys[0] if not suggest and len(keys)==1 and self.doc.nodes[keys[0]].get("data-vs-connector") else None
        vx,vy,w,h=self.doc.viewbox
        info={"start":(vx+w*.35,vy+h*.5),"end":(vx+w*.65,vy+h*.5),"kind":"arrow","color":"#333333","width":2.,"head":10.}
        if suggest:
            if self.blank or not self.region or tuple(self.doc.viewbox)!=(0,0,*self.original.size):
                self.status.set("请在左侧原图框选一个单独的直线或箭头，四周留少量背景。");return
            try:
                from .region_connector import suggest_connector
                info=suggest_connector(self.original,tuple(self.region))
            except Exception as exc:self.status.set("拟合未完成："+str(exc)[:300]);return
        if key:
            try:self.doc.require_editable(key);info=self.doc.connector_info(key)
            except Exception as exc:self.status.set(str(exc));return
        elif not suggest and self.region and self.doc.viewbox==(0.,0.,float(self.original.width),float(self.original.height)):
            x,y,X,Y=self.region;info.update(start=(x,(y+Y)/2),end=(X,(y+Y)/2))
        dlg=tk.Toplevel(self.window);dlg.title("编辑原生连接符" if key else "添加原生连接符");dlg.transient(self.window)
        prior=self.window.grab_current()
        pane=ttk.Frame(dlg,padding=12);pane.pack(fill="both",expand=True)
        ttk.Label(pane,text="手工核对后添加/编辑符号；不推断分子关系。坐标为对象本地 SVG 单位，新增符号位于顶层。",wraplength=420).grid(row=0,column=0,columnspan=2,sticky="w",pady=4)
        if suggest:
            crop=white(self.original.crop(self.region));crop.thumbnail((360,140),Image.Resampling.LANCZOS)
            dlg.source_photo=ImageTk.PhotoImage(crop,master=dlg)
            ttk.Label(pane,image=dlg.source_photo).grid(row=8,column=0,columnspan=2,pady=4)
            ttk.Label(pane,text="根据选区拟合的建议值。请核对箭头类型和方向；应用仅新增原生连接符，不删除旧路径。",wraplength=420).grid(row=9,column=0,columnspan=2)
        fields={}
        for i,(name,label,value) in enumerate((("kind","类型 arrow / filled_arrow / inhibition / line",info["kind"]),("start","起点 x,y",",".join(map(str,info["start"]))),("end","终点 x,y",",".join(map(str,info["end"]))),("color","颜色 #RRGGBB",info["color"]),("width","线宽",info["width"]),("head","箭头/横杠大小",info["head"])),1):
            fields[name]=tk.StringVar(dlg,value)
            ttk.Label(pane,text=label).grid(row=i,column=0,sticky="w",pady=3)
            widget=ttk.Combobox(pane,textvariable=fields[name],values=KINDS,state="readonly") if name=="kind" else ttk.Entry(pane,textvariable=fields[name])
            widget.grid(row=i,column=1,sticky="ew",padx=6)
        def close():
            dlg.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def reverse():
            start,end=fields["start"].get(),fields["end"].get()
            fields["start"].set(end);fields["end"].set(start)
        def apply():
            try:
                values={k:v.get() for k,v in fields.items()}
                for k in ("start","end"):values[k]=tuple(float(v.strip()) for v in values[k].split(","))
                for k in ("width","head"):values[k]=float(values[k])
                if key:self.doc.edit_connector(key,**values);new=key
                else:new=self.doc.add_connector(**values)
            except Exception as exc:messagebox.showerror("未修改",str(exc),parent=dlg);return
            close();self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(new);self.tree.see(new);self.select()
            self.status.set("已保存原生连接符到工作副本；可移动、改色、反向及撤销。请复核科学含义。")
        ttk.Button(pane,text="交换起终点",command=reverse).grid(row=7,column=0,pady=8)
        ttk.Button(pane,text="应用",command=apply).grid(row=7,column=1,pady=8)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def erase_lasso(self):
        self._erase_review(False)

    def erase_brush(self):
        self._erase_review(True)

    def _erase_review(self,brush):
        keys=tuple(self.tree.selection())
        if not self.region or not 1<=len(keys)<=32:
            self.status.set("先框选残留区域，再选中1–32条待擦除的平面矢量路径。");return
        from .mask_picker import PolygonPicker,BrushPicker
        from .vector_eraser import propose,propose_strokes,apply
        state=xml(self.doc.root)
        def evaluate(points):
            try:
                if state!=xml(self.doc.root):raise ValueError("画布已改变，请重新选择")
                proposal=propose_strokes(self.doc,keys,points) if brush else propose(self.doc,keys,points)
            except Exception as exc:self.status.set("擦除未完成："+str(exc));return
            dlg=tk.Toplevel(self.window);dlg.title("矢量橡皮擦预览");dlg.transient(self.window)
            prior=self.window.grab_current();pane=ttk.Frame(dlg,padding=10);pane.pack()
            photos=[]
            for col,(label,im) in enumerate((("擦除前",proposal["before"]),("擦除后",proposal["after"]))):
                a,b,A,B=proposal["box"];crop=im.crop((max(0,a-8),max(0,b-8),min(im.width,A+8),min(im.height,B+8)));crop.thumbnail((360,300),Image.Resampling.LANCZOS)
                photo=ImageTk.PhotoImage(white(crop),master=dlg);photos.append(photo)
                ttk.Label(pane,text=label).grid(row=0,column=col)
                ttk.Label(pane,image=photo).grid(row=1,column=col,padx=5,pady=6)
            dlg.photos=photos
            ttk.Label(pane,text=f"擦除 {len(proposal['changes'])} 条选中路径的轮廓内部分；轮廓外像素变化 0。保留其他对象，不自动补全缺失背景。",wraplength=700).grid(row=2,column=0,columnspan=2,pady=6)
            def close():
                dlg.destroy()
                if prior is not None and prior.winfo_exists():prior.grab_set()
            def accept():
                try:apply(self.doc,proposal,confirmed=True)
                except Exception as exc:messagebox.showerror("未擦除",str(exc),parent=dlg);return
                close();self.preview=self.doc.preview();self.refresh_tree();self.selection_box()
                self.status.set(f"矢量擦除完成（{proposal.get('stroke_count',1)} 笔），可 Ctrl+Z 整体撤销。")
            ttk.Button(pane,text="取消",command=close).grid(row=3,column=0)
            ttk.Button(pane,text="确认擦除",command=accept).grid(row=3,column=1)
            dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()
        (BrushPicker if brush else PolygonPicker)(self.window,self.preview,self.region,evaluate)

    def patch_background_sampled(self,*,gradient=False):
        if not self.region or len(self.tree.selection())!=1:
            self.status.set("先框选修补区，并选择背景图层锚点。");return
        from .color_sampler import pick
        state=xml(self.doc.root);keys=tuple(self.tree.selection());region=tuple(self.region)
        def valid():
            return state==xml(self.doc.root) and keys==tuple(self.tree.selection()) and region==tuple(self.region or ())
        def chosen(result):
            if not valid():
                self.status.set("画布或选择已改变，请重新取色。");return
            if not gradient:
                self.patch_background(sampled_color=result["color"]);return
            def second(other):
                if not valid():
                    self.status.set("画布或选择已改变，请重新取色。");return
                self.patch_background(sampled_color=result["color"],sampled_end=other["color"],gradient_points=[result["point"],other["point"]])
            self.status.set("已选渐变起点，请选第二个颜色位置。")
            pick(self.window,self.doc.preview(),region,second)
        try:pick(self.window,self.doc.preview(),region,chosen)
        except Exception as exc:self.status.set("取色未完成："+str(exc))

    def patch_background(self,*,sampled_color=None,sampled_end=None,gradient_points=None):
        keys=tuple(self.tree.selection())
        if not self.region or len(keys)!=1:
            self.status.set("先框选修补区，并选中其下方的根级背景图形作为图层锚点。");return
        from tkinter import colorchooser
        from .mask_picker import PolygonPicker
        from .background_patch import propose,apply
        color=colorchooser.askcolor(parent=self.window,initialcolor=sampled_color or "#ffffff",title="确认背景修补颜色")[1]
        if not color:return
        end=sampled_end
        if end is None and messagebox.askyesno("渐变修补","使用横向双色渐变？否则使用纯色。",parent=self.window):
            end=colorchooser.askcolor(parent=self.window,title="选择渐变终点颜色")[1]
            if not end:return
        state=xml(self.doc.root)
        def evaluate(points):
            try:
                if state!=xml(self.doc.root):raise ValueError("画布已改变，请重新选择")
                proposal=propose(self.doc,keys[0],points,color,end_color=end,gradient_points=gradient_points)
            except Exception as exc:self.status.set("修补未完成："+str(exc));return
            dlg=tk.Toplevel(self.window);dlg.title("局部背景修补预览");dlg.transient(self.window)
            prior=self.window.grab_current();pane=ttk.Frame(dlg,padding=10);pane.pack()
            photos=[]
            for col,(label,im) in enumerate((("修补前",proposal["before"]),("修补后",proposal["after"]))):
                crop=im.crop(self.region);crop.thumbnail((360,300),Image.Resampling.LANCZOS)
                photo=ImageTk.PhotoImage(white(crop),master=dlg);photos.append(photo)
                ttk.Label(pane,text=label).grid(row=0,column=col)
                ttk.Label(pane,image=photo).grid(row=1,column=col,padx=5,pady=5)
            dlg.photos=photos
            ttk.Label(pane,text="新增可编辑矢量补片，位于指定背景图层之上。轮廓外像素变化 0；不是原始遮挡结构恢复，请核对生物学含义。",wraplength=690).grid(row=2,column=0,columnspan=2)
            def close():
                dlg.destroy()
                if prior is not None and prior.winfo_exists():prior.grab_set()
            def accept():
                try:key=apply(self.doc,proposal,confirmed=True)
                except Exception as exc:messagebox.showerror("未修补",str(exc),parent=dlg);return
                close();self.preview=self.doc.preview();self.refresh_tree()
                self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
                self.status.set("已添加独立矢量背景补片，可继续修改或撤销。")
            ttk.Button(pane,text="取消",command=close).grid(row=3,column=0)
            ttk.Button(pane,text="确认修补",command=accept).grid(row=3,column=1)
            dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()
        PolygonPicker(self.window,self.preview,self.region,evaluate)

    def cut_lasso(self):
        keys=tuple(self.tree.selection())
        if not self.region or not 1<=len(keys)<=16:
            self.status.set("先框选原图区域，并选择1–16个需要切分的纯色跨界路径。");return
        if self.doc.viewbox!=(0.,0.,float(self.original.width),float(self.original.height)):
            self.status.set("原图与 SVG 坐标不一致。");return
        from .mask_picker import PolygonPicker
        def evaluate(points):
            if not messagebox.askyesno("确认几何切分","沿刚才的轮廓切分所选路径，保留内外两部分。若出现任何像素差异则拒绝。"
                "不会恢复被遮挡结构，也不会识别生物学对象。请核查轮廓及后续移动效果。",parent=self.window):return
            result={}
            self.execute(lambda:result.update(self.doc.cut_polygon(keys,points)))
            if result and result.get("document_pixels_exact"):
                ids=result["inside_ids"]
                if ids:self.tree.selection_set(ids);self.tree.see(ids[0]);self.select()
                self.status.set(f"成功切分 {len(ids)} 条；跳过 {len(result['skipped'])} 条。原始渲染完全一致。"
                                +(" 可将内侧路径加入命名集合。" if ids else " 未改变原图。"))
        PolygonPicker(self.window,self.original,self.region,evaluate)

    def lasso_candidates(self):
        if not self.region:
            self.status.set("先在原图上框选较小区域，再勾画对象轮廓。建议先空间拆分。");return
        if self.doc.viewbox!=(0.,0.,float(self.original.width),float(self.original.height)):
            self.status.set("原图与 SVG 坐标不一致。");return
        from .mask_picker import PolygonPicker,review
        from .mask_candidates import mask_candidates
        def chosen(keys):
            self.tree.selection_set(keys)
            if keys:self.tree.see(keys[0])
            self.select()
            self.status.set(f"已选 {len(keys)} 个审核路径；可命名集合。请复核跨界轮廓。")
        def evaluate(points):
            try:result=mask_candidates(self.doc,points)
            except Exception as exc:self.status.set(f"轮廓候选失败：{exc}");return
            if not result["rows"]:self.status.set(f"未发现支持的相交路径；高清限制跳过 {result.get('skipped_large_canvas',0)} 个。");return
            review(self.window,result,chosen)
        PolygonPicker(self.window,self.original,self.region,evaluate)

    def select_region_candidates(self):
        if not self.region:
            self.status.set("请先在原图框选区域。");return
        if self.doc.viewbox!=(0.,0.,float(self.original.width),float(self.original.height)):
            self.status.set("原图与 SVG 坐标不一致。");return
        from .region_candidates import candidates
        try:
            result=candidates(self.doc,self.region)
            keys=result["contained"]
            self.tree.selection_set(keys)
            if keys:self.tree.see(keys[0])
            self.select()
            self.status.set(f"框内候选 {len(keys)} 个；跨界 {len(result['crossing'])} 个未选；"
                            f"跳过 {result['skipped']} 个不支持或受保护对象。请逐个核查后命名集合。")
        except Exception as exc:self.status.set(f"候选选择失败：{exc}")

    def import_proposals(self):
        from .ai_regions import load
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("AI区域候选","*.json")])
        if not path:return
        try:rows=load(path,self.original)
        except Exception as exc:self.status.set(f"导入失败：{exc}");return
        self.show_proposals(rows)

    def request_proposals(self):
        if self.region_request is not None:return
        from .ai_profiles import load_profiles
        from .ai_vision import VisionConfig
        from .ai_regions import suggest,load
        from concurrent.futures import ThreadPoolExecutor
        try:profile=load_profiles()["vision"]
        except Exception as exc:self.status.set(f"AI配置无法读取：{exc}");return
        base=simpledialog.askstring("AI 区域定位","视觉接口基础地址",initialvalue=profile.base_url,parent=self.window)
        if not base:return
        model=simpledialog.askstring("AI 区域定位","支持图片输入的模型名",initialvalue=profile.model,parent=self.window)
        if not model:return
        try:
            config=VisionConfig(base.strip(),model.strip())
            config.endpoint("/chat/completions")
        except ValueError as exc:self.status.set(str(exc));return
        if not messagebox.askyesno("授权本次图片发送",
                "向 "+config.base_url+" 发送当前原图，可能计费。仅发送有授权且非敏感的科研示意图；"
                "不发送患者信息、密钥文件或其他资料。返回结果只作为候选框。是否授权？",parent=self.window):return
        key=simpledialog.askstring("接口密钥","请输入该服务专用密钥（仅此次使用，不保存）",show="*",parent=self.window)
        if not key:return
        original=self.original.copy()
        def run():
            with TemporaryDirectory(prefix="vs-regions-") as tmp:
                src=Path(tmp)/"reference.png";dest=Path(tmp)/"regions.json"
                original.save(src,format="PNG")
                suggest(src,dest,config,key,consent=True)
                return load(dest,original)
        executor=ThreadPoolExecutor(max_workers=1)
        try:future=executor.submit(run)
        except Exception:
            executor.shutdown(wait=False);raise
        self.region_request=(executor,future)
        busy=tk.Toplevel(self.window);busy.title("AI 区域定位");busy.transient(self.window)
        ttk.Label(busy,text="正在请求已授权的视觉接口。返回后需人工核对。",padding=16).pack()
        progress=ttk.Progressbar(busy,mode="indeterminate",length=270);progress.pack(padx=12,pady=8);progress.start(15)
        busy.protocol("WM_DELETE_WINDOW",lambda:None);busy.grab_set()
        self.status.set("正在请求 AI 区域候选…")
        def poll():
            if not future.done():
                self.window.after(80,poll);return
            self.region_request=None
            executor.shutdown(wait=False)
            progress.stop();busy.destroy();self.window.grab_set()
            try:rows=future.result()
            except Exception as exc:self.status.set("AI候选请求失败："+str(exc));return
            self.status.set(f"收到 {len(rows)} 个待核对候选，不自动编辑图形。")
            self.show_proposals(rows)
        self.window.after(80,poll)

    def show_proposals(self,rows):
        if not rows:self.status.set("没有候选区域。");return
        dlg=tk.Toplevel(self.window);dlg.title("审核视觉候选（不代表科学结论）");dlg.transient(self.window)
        ttk.Label(dlg,text="选择一个候选，仅在原图上显示框；可手动调整。不会自动编辑或创建集合。",wraplength=520,padding=8).pack()
        lst=tk.Listbox(dlg,width=68,height=12,exportselection=False)
        for row in rows:lst.insert("end",f"{row['kind']} | {row['name']} | {row['pixel_box']}")
        lst.pack(fill="both",expand=True,padx=8);lst.selection_set(0)
        def close():
            dlg.destroy();self.window.grab_set()
        def choose():
            sel=lst.curselection()
            if not sel:return
            row=rows[sel[0]];self.region=tuple(row["pixel_box"])
            self.region_info.set("AI候选："+row["name"]);self.draw();close()
            self.status.set("候选框已显示。请对照原图，必要时重画框，再使用空间拆分或区域候选。")
        ttk.Button(dlg,text="显示候选框",command=choose).pack(pady=6)
        dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()

    def create_set(self):
        keys=self.tree.selection()
        if len(keys)<2:self.status.set("请先框选拆分或多选至少两个对象。");return
        name=simpledialog.askstring("命名对象集合","例如：线粒体1（人工确认成员，不改变绘制顺序）",parent=self.window)
        if name:
            self.execute(lambda:self.doc.name_object_set(keys,name))
            if name.strip() in self.doc.object_sets():self.set_name.set(name.strip())

    def select_set(self):
        keys=self.doc.object_sets().get(self.set_name.get(),[])
        if keys:
            self.tree.selection_set(keys);self.tree.see(keys[0]);self.select()

    def remove_set(self):
        name=self.set_name.get()
        if name:self.execute(lambda:self.doc.remove_object_set(name))

    def gradient_candidates(self):
        if not self.region:self.status.set("请先在原图框选一处疑似渐变区域。");return
        if self.doc.viewbox!=(0.,0.,float(self.original.width),float(self.original.height)):
            self.status.set("原图与 SVG 坐标不一致。");return
        from .gradient_rebuild import suggest
        try:result=suggest(self.doc.root,self.region)
        except Exception as exc:self.status.set(str(exc));return
        rows=result["candidates"]
        if not rows:self.status.set("未发现符合连续色块条件的候选。保留原图。");return
        popup=tk.Toplevel(self.window);popup.title("审核渐变色块候选");popup.transient(self.window)
        prior=self.window.grab_current()
        ttk.Label(popup,text="以下仅为空间及颜色候选，不保证可成功拟合。选中后查看原图，再单独执行重建渐变。",padding=8,wraplength=580).pack()
        lst=tk.Listbox(popup,width=76,height=min(12,len(rows)),exportselection=False)
        for row in rows:
            lst.insert("end",f"{row['bands']} 色块 | {row['vertices']} 点 | {tuple(round(v,1) for v in row['box'])}")
        lst.pack(fill="both",expand=True,padx=8);lst.selection_set(0)
        def close():
            popup.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def choose():
            sel=lst.curselection()
            if not sel:return
            ids=rows[sel[0]]["ids"];close()
            self.tree.selection_set(ids);self.tree.see(ids[0]);self.select()
            self.status.set("已选候选色块，尚未修改图形。请检查后使用重建渐变。")
        ttk.Button(popup,text="选择候选色块",command=choose).pack(pady=8)
        popup.protocol("WM_DELETE_WINDOW",close);popup.grab_set()

    def gradient_editor(self):
        keys=self.tree.selection()
        if len(keys)!=1:self.status.set("请选择一个原生渐变对象。");return
        key=keys[0]
        try:
            self.doc.require_editable(key)
            _,rows=self.doc.gradient_stops(key)
        except Exception as exc:self.status.set(str(exc));return
        popup=tk.Toplevel(self.window);popup.title("原生渐变色标");popup.transient(self.window)
        prior=self.window.grab_current()
        frame=ttk.Frame(popup,padding=10);frame.pack(fill="both",expand=True)
        lst=tk.Listbox(frame,width=48,height=min(12,len(rows)),exportselection=False)
        lst.pack(fill="both",expand=True)
        for i,row in enumerate(rows):lst.insert("end",f"{i+1} | {row['offset']:.3f} | {row['color']} | α {row['opacity']:.2f}")
        lst.selection_set(0)
        ttk.Label(frame,text="编辑单个色标；共享渐变自动复制，不改变其他对象。",wraplength=400).pack(pady=4)
        def close():
            popup.destroy()
            if prior is not None and prior.winfo_exists():prior.grab_set()
        def apply():
            indices=lst.curselection()
            if not indices:return
            i=indices[0];row=rows[i]
            color=colorchooser.askcolor(color=row["color"],parent=popup)[1]
            if color is None:return
            opacity=simpledialog.askfloat("色标透明度","0–1",initialvalue=row["opacity"],minvalue=0,maxvalue=1,parent=popup)
            if opacity is None:return
            offset=simpledialog.askfloat("色标位置","0–1（保持顺序）",initialvalue=row["offset"],minvalue=0,maxvalue=1,parent=popup)
            if offset is None:return
            try:self.doc.edit_gradient_stop(key,i,color=color,opacity=opacity,offset=offset)
            except Exception as exc:messagebox.showerror("未修改",str(exc),parent=popup);return
            close();self.preview=self.doc.preview();self.refresh_tree();self.selection_box()
            self.status.set("已更新原生渐变色标，可撤销。")
        ttk.Button(frame,text="编辑选中色标",command=apply).pack(pady=5)
        popup.protocol("WM_DELETE_WINDOW",close);popup.grab_set()

    def reconstruct_gradient(self):
        keys=self.tree.selection()
        if len(keys)<3:self.status.set("请选择至少3个连续、纯色、不透明的根层色块。");return
        if not messagebox.askyesno("原生渐变重建",
            "将所选色块的联合轮廓拟合成一个可编辑线性或径向渐变。仅限连续纯色多边形或矩形；不支持文字、描边、复杂遮挡。"
            "原图局部误差或轮廓检查失败则回滚。请复核，可撤销。继续？",parent=self.window):return
        result={}
        self.execute(lambda:result.update(self.doc.reconstruct_gradient(keys,self.original)))
        if result:self.status.set(f"渐变：{result['kind']}；色块 {result['bands_before']}→1；坐标点 {result['vertices_before']}→{result['vertices_after']}；"
                                  f"原图局部 MAE {result['source_mae_before']:.3f}→{result['source_mae_after']:.3f}。请复核。")

    def fit_curves(self):
        keys=self.tree.selection()
        tolerance=simpledialog.askfloat("贝塞尔曲线拟合","所选路径（无选择则全图）；采样容差 0–0.75 像素。\n近似操作，不能保证拓扑或科学语义，请放大检查细节。",
                                     initialvalue=.6,minvalue=.01,maxvalue=.75,parent=self.window)
        if tolerance is None:return
        result={}
        self.execute(lambda:result.update(self.doc.fit_curves(keys or None,tolerance=tolerance)))
        if result:self.status.set(f"生成 {result['cubic_segments']} 段三次曲线；坐标对减少 {result['coordinate_pairs_before']-result['coordinate_pairs_after']}；"
                                  f"RGBA MAE {result['rgba_mae']:.4f}。请复核，支持撤销。")

    def simplify_paths(self):
        keys=self.tree.selection()
        if not messagebox.askyesno("受限路径简化",
                "仅简化"+("所选" if keys else "全图")+"符合条件的闭合多边形。容差最多0.5像素；不是无损操作。"
                "微小轮廓、文字、线条保持原样；超过渲染误差阈值会回滚。请检查箭头及细节，可撤销。继续？",
                parent=self.window):return
        result={}
        def action():result.update(self.doc.simplify_polygons(keys or None))
        self.execute(action)
        if result:self.status.set(f"减少 {result['removed_nodes']} 个节点；RGBA MAE {result['rgba_mae']:.4f}；"
                                  f"明显变化像素 {result['fraction_pixels_delta_gt16']:.2%}。请复核，可撤销。")

    def split_selected_region(self):
        if not self.region:
            self.status.set("请先在左侧原图拖动框选需要编辑的细胞或局部对象。");return
        self.spatial_split()

    def spatial_split(self):
        region=None
        if self.region:
            if self.doc.viewbox!=(0.,0.,float(self.original.width),float(self.original.height)):
                self.status.set("框选拆分要求 SVG 与原图坐标一致。");return
            region=self.region
        msg="拆分框内完整的局部轮廓，并选中可独立移动的路径。" if region else "按空间网格拆分跨区域复合路径。"
        if not messagebox.askyesno("空间拆分",msg+" 仅保留逐像素完全一致的结果；不是细胞器语义识别。",parent=self.window):return
        result={}
        def action():result.update(self.doc.split_spatial(region=region))
        self.execute(action)
        if result:
            ids=result["region_ids"]
            if ids:self.tree.selection_set(ids);self.tree.see(ids[0])
            self.status.set(f"拆分 {result['split_paths']} 条复合路径，生成 {result['new_paths']} 条局部路径。渲染完全一致。"
                            f" 框内选中 {len(ids)} 个路径；可用移动按钮整体平移。")

    def region_first_replace(self):
        keys=tuple(self.tree.selection())
        if self.blank or not keys or self.original.size!=self.preview.size or tuple(self.doc.viewbox)!=(0,0,*self.preview.size):
            self.status.set("需要对齐的原图及明确选中的旧根路径；先在左侧原图框选对象。");return
        if self.region_replace_dialog is not None and self.region_replace_dialog.window.winfo_exists():
            self.region_replace_dialog.window.lift();return
        try:
            import os
            from .runtime_settings import load
            from .cell_engine import LocalCellRuntime
            from .region_trace_dialog import RegionTraceDialog
            from .region_replace import propose,apply
            values=load()
            paths=self.region_runtime_paths or (values.get("cell_checkout") or os.environ.get("VECTORSTUDIO_CELL_CHECKOUT"),values.get("cell_python") or os.environ.get("VECTORSTUDIO_CELL_PYTHON"))
            if not all(paths):raise ValueError("请先配置 Cell Precision 64 运行环境")
            runtime=LocalCellRuntime(*paths)
            state=xml(self.doc.root)
            def replace(result):
                try:
                    if xml(self.doc.root)!=state:raise ValueError("画布已改变，请重新开始")
                    q=propose(self.doc,self.original,keys,result)
                except Exception as exc:
                    messagebox.showerror("未替换",str(exc)[:400],parent=self.region_replace_dialog.window);return False
                owner=self.region_replace_dialog.window;dlg=tk.Toplevel(owner);dlg.title("核对原位替换");dlg.transient(owner)
                pane=ttk.Frame(dlg,padding=10);pane.pack()
                photos=[];x,y,X,Y=q["box"]
                for i,(label,im) in enumerate((("当前画布",q["before"]),("选中旧路径清除后",q["cleared"]),("新对象原位放回",q["after"]))):
                    crop=im.crop((max(0,x-8),max(0,y-8),min(im.width,X+8),min(im.height,Y+8)))
                    crop.thumbnail((260,280),Image.Resampling.LANCZOS)
                    ph=ImageTk.PhotoImage(white(crop),master=dlg);photos.append(ph)
                    ttk.Label(pane,text=label).grid(row=0,column=i);ttk.Label(pane,image=ph).grid(row=1,column=i,padx=4)
                dlg.photos=photos;accepted=[]
                ttk.Label(pane,text=f"已清除 {q['cleared_pixels']} 像素；掩膜外变化 0。旧路径的框外部分保留并锁定。请确认对象内没有残留或遮盖其他元素；不可见背景不会自动恢复。",wraplength=760).grid(row=2,column=0,columnspan=3,pady=8)
                def close():dlg.destroy();owner.grab_set()
                def approve():
                    try:key=apply(self.doc,q,confirmed=True)
                    except Exception as exc:messagebox.showerror("未应用",str(exc)[:400],parent=dlg);return
                    accepted.append(key);close()
                ttk.Button(pane,text="取消",command=close).grid(row=3,column=0)
                ttk.Button(pane,text="确认原位替换",command=approve).grid(row=3,column=2)
                dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set();owner.wait_window(dlg)
                if not accepted:return False
                self.preview=self.doc.preview();self.refresh_tree();self.tree.selection_set(accepted[0]);self.tree.see(accepted[0]);self.select();self.selection_box()
                self.status.set("原位替换完成。新对象可独立移动，Ctrl+Z 整体撤销。");return True
            self.region_replace_dialog=RegionTraceDialog(self.window,self.original,runtime,None,on_replace=replace,initial_box=self.region)
        except Exception as exc:self.status.set("区域替换未启动："+str(exc)[:400])

    def rebuild_region(self):
        keys=self.tree.selection()
        if not keys:return
        raw=simpledialog.askstring("局部重新描摹","原图像素 x0,y0,x1,y1（选中连续根对象；不可覆盖文字）",
                                   initialvalue=",".join(map(str,self.region)) if self.region else "",parent=self.window)
        if not raw:return
        try:
            box=tuple(int(v.strip()) for v in raw.split(","))
            if len(box)!=4:raise ValueError("必须输入四个整数")
        except ValueError as exc:self.status.set(str(exc));return
        if not messagebox.askyesno("确认局部替换",
                "使用原图指定区域重新描摹，替换所选对象。仅限孤立示意图区域；"
                "区域内原有文字像素可能变为路径。请检查结果，可撤销。继续？",parent=self.window):return
        from .region_patch import replace_region
        self.status.set("正在本机局部描摹（限100万像素）…")
        self.window.configure(cursor="watch");self.window.update_idletasks()
        try:
            result={}
            def action():
                import os
                from .cell_engine import LocalCellRuntime
                checkout=os.environ.get("VECTORSTUDIO_CELL_CHECKOUT")
                python=os.environ.get("VECTORSTUDIO_CELL_PYTHON")
                runtime=LocalCellRuntime(checkout,python) if checkout and python else None
                replace_region(self.doc,self.original,keys,box,auto=True,cell_runtime=runtime,report=result)
            self.execute(action)
            if result:self.status.set(f"局部择优 {result['fusion']['winner']}：视觉损失 {result['before_loss']:.5f} → {result['after_loss']:.5f}；选区外像素一致。请复核。")
        finally:self.window.configure(cursor="")

    def extract_scientific_object(self):
        if not self.region:
            self.status.set("先在左侧原图框选对象所在区域；可使用 AI 定位提供候选框。");return
        if tuple(self.doc.viewbox)!=(0,0,*self.preview.size) or self.preview.size!=self.original.size:
            self.status.set("需要原图与当前矢量画布保持相同像素坐标。");return
        from .mask_picker import PolygonPicker
        from .scientific_objects import propose_contour, apply_contour
        name=simpledialog.askstring("提取科研对象","请输入对象名称，例如线粒体 1。",parent=self.window)
        if not name:return
        state=xml(self.doc.root)
        def evaluate(points):
            try:
                if xml(self.doc.root)!=state:raise ValueError("画布已改变，请重新框选")
                proposal=propose_contour(self.doc,points,name)
            except Exception as exc:
                self.status.set("提取未完成："+str(exc));return
            row=proposal["report"]
            if row["status"]!="partial_group":
                self.status.set("未能独立提取："+row.get("reason","未知原因"));return
            dlg=tk.Toplevel(self.window);dlg.title("审阅科研对象提取");dlg.transient(self.window)
            prior=self.window.grab_current()
            pane=ttk.Frame(dlg,padding=10);pane.pack(fill="both",expand=True)
            photos=[]
            for col,(label,im) in enumerate((("当前图",proposal["before"]),("隔离对象",proposal["isolated"]),("移除对象后",proposal["removed"]),("未变化区域（橙色）",proposal["coverage_review"]))):
                crop=im.crop(proposal["box"]);crop.thumbnail((240,260),Image.Resampling.LANCZOS)
                photo=ImageTk.PhotoImage(white(crop),master=dlg);photos.append(photo)
                ttk.Label(pane,text=label).grid(row=0,column=col)
                ttk.Label(pane,image=photo).grid(row=1,column=col,padx=5,pady=6)
            dlg.photos=photos
            note=f"候选路径 {row['child_count']} 条；轮廓内可见变化 {row['visible_mask_coverage']:.1%}（原算法 {row['baseline_visible_pixels']} 像素，当前 {row['visible_pixels']} 像素）。橙色表示移除时未变化的区域，可能为背景、遮挡或未提取结构，不是识别错误率。请人工检查完整性及误选。"
            ttk.Label(pane,text=note,wraplength=760).grid(row=2,column=0,columnspan=4,pady=6)
            def close():
                dlg.destroy()
                if prior is not None and prior.winfo_exists():prior.grab_set()
            def approve():
                try:key=apply_contour(self.doc,proposal,confirmed=True)
                except Exception as exc:
                    messagebox.showerror("未应用",str(exc),parent=dlg);return
                close();self.preview=self.doc.preview();self.refresh_tree()
                self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
                self.status.set("已应用人工审阅的候选组合，可整体操作；未验证生物对象完整性。")
            ttk.Button(pane,text="取消",command=close).grid(row=3,column=0,pady=6)
            ttk.Button(pane,text="确认候选组合",command=approve).grid(row=3,column=3,pady=6)
            dlg.protocol("WM_DELETE_WINDOW",close);dlg.grab_set()
        PolygonPicker(self.window,self.preview,self.region,evaluate)

    def enter_object_scope(self):
        keys=self.tree.selection()
        if len(keys)!=1 or tag(self.doc.nodes[keys[0]])!="g":
            self.status.set("请选择一个完整的科研对象组合。");return
        key=keys[0]
        try:self.doc.require_editable(key)
        except ValueError as exc:self.status.set(str(exc));return
        self.object_scope=key;self.deep_pick.set(False)
        self.scope_text.set("内部："+(self.doc.nodes[key].get("data-name") or key))
        self.tree.item(key,open=True);self.tree.selection_remove(*keys);self.select()
        self.status.set("已进入对象内部；点击子对象，勾选组内路径可精修。")

    def leave_object_scope(self):
        key=self.object_scope
        node=self.doc.nodes.get(key)
        parent=self.doc.parents.get(node)
        self.object_scope=parent.get("id") if parent is not None and parent is not self.doc.root else None
        self.deep_pick.set(False)
        self.scope_text.set("内部："+(parent.get("data-name") or self.object_scope) if self.object_scope else "整图对象")
        if key and self.tree.exists(key):self.tree.selection_set(key);self.tree.see(key);self.select()
        self.status.set("已返回上一层对象。")

    def confirm_object(self):
        keys=tuple(self.tree.selection())
        if not keys:return
        name=simpledialog.askstring("确认科研对象","核对全部组成路径后命名，例如线粒体 1。不会自动补全遗漏结构。",parent=self.window)
        if not name:return
        try:
            from .scientific_objects import confirm
            key=confirm(self.doc,keys,name)
            self.preview=self.doc.preview();self.refresh_tree()
            self.tree.selection_set(key);self.tree.see(key);self.select();self.selection_box()
            self.status.set("已确认独立矢量对象；可整体复制、导出、删除或替换。请复核科学结构。")
        except Exception as exc:self.status.set("未确认："+str(exc))

    def collect_selected_object(self):
        keys=tuple(self.tree.selection())
        if not keys:return
        name=simpledialog.askstring("收藏科研对象","素材名称",initialvalue=self.doc.nodes[keys[0]].get("data-name") or "",parent=self.window)
        if not name:return
        category=simpledialog.askstring("素材分类","分类",initialvalue="个人科研对象",parent=self.window)
        if category is None:return
        tags=simpledialog.askstring("检索关键词","中英文关键词",initialvalue=name,parent=self.window)
        if tags is None:return
        provenance=simpledialog.askstring("素材来源","原图来源或自制记录（原作者、文章或 DOI 等）",parent=self.window)
        if not provenance:return
        license=simpledialog.askstring("使用许可","填写真实许可；不明确请保留待核实",initialvalue="Unknown; user must verify",parent=self.window)
        if not license:return
        if not messagebox.askyesno("收藏确认","仅保存在本机；请确保有权复制和修改。未核实许可不能视为出版授权。继续？",parent=self.window):return
        try:
            from .asset_library import Library
            from .scientific_objects import collect_selection
            library=self.asset_panel.library if self.asset_panel is not None else (self.asset_library or Library())
            result=collect_selection(self.doc,keys,library,name,category=category,tags=tags,
                                     provenance=provenance,license=license,confirmed=True)
            if self.asset_panel is not None:
                self.asset_panel.query.set(name if result["new"] else "")
                self.asset_panel.refresh(reset=True)
            self.status.set("已收藏原生 SVG 至本地 AssetHub；"+("新增素材" if result["new"] else "已去重并更新来源"))
        except Exception as exc:self.status.set("收藏未完成："+str(exc))

    def export_selected_object(self):
        keys=tuple(self.tree.selection())
        if not keys:return
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".svg",filetypes=[("独立 SVG","*.svg")])
        if not path:return
        try:
            from .scientific_objects import export_selection
            export_selection(self.doc,keys,path)
            self.status.set("已导出透明背景原生 SVG；请核对对象边界及结构。")
        except Exception as exc:self.status.set("导出未完成："+str(exc))

    def group(self):
        keys=self.tree.selection()
        self.execute(lambda:self.doc.group(keys))

    def ungroup(self):
        if self.selected:self.execute(lambda:self.doc.ungroup(self.selected))

    def open_quality(self):
        from .quality_dialog import QualityDialog
        try:
            if self.quality_dialog is None or not self.quality_dialog.window.winfo_exists():
                self.quality_dialog=QualityDialog(self.window,self.original,self.doc.preview(),stage="编辑后整图",stem=self.stem)
            else:self.quality_dialog.window.lift()
        except Exception as exc:self.status.set(f"质量分析失败：{exc}")

    def export_attribution(self):
        from .asset_attribution import export_report
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".txt",
                 initialfile=self.stem+"-asset-credits.txt",filetypes=[("TXT","*.txt")],confirmoverwrite=False)
        if not path:return
        try:
            library=self.asset_panel.library if self.asset_panel is not None else self.asset_library
            export_report(path,self.doc,library)
            self.status.set("已保存素材来源与许可核对清单；发表前请人工确认。")
        except Exception as exc:self.status.set("未导出署名："+str(exc))

    def save_session(self):
        name=filedialog.asksaveasfilename(parent=self.window,defaultextension=".vsproj",
                initialfile=self.stem+".vsproj",filetypes=[("VectorStudio 项目","*.vsproj")],confirmoverwrite=False)
        if name:
            try:
                save_project(name,self.original,self.doc)
                self.saved_state=xml(self.doc.root)
                self.status.set("项目已保存：包含只读原图参考与可编辑 SVG。")
            except Exception as exc:self.status.set(f"项目未保存：{exc}")

    def save(self):
        filename=filedialog.asksaveasfilename(parent=self.window,defaultextension=".svg",
                    initialfile=self.stem+"-edited.svg",filetypes=[("SVG","*.svg")],confirmoverwrite=False)
        if filename:
            try:
                self.doc.export(filename);self.saved_state=xml(self.doc.root)
                self.status.set("已保存独立编辑版 SVG。")
            except Exception as exc:self.status.set(f"未保存：{exc}")

    def export_pptx(self):
        from .pptx_dialog import PPTXDialog
        if self.pptx is not None and self.pptx.window.winfo_exists():return
        try:self.pptx=PPTXDialog(self.window,self.doc.export,self.stem+"-edited")
        except Exception as exc:self.status.set(f"未导出：{exc}")

    def close(self):
        for dialog in (self.region_add_dialog,self.region_replace_dialog):
            if dialog is not None and dialog.window.winfo_exists() and not dialog.close():return False
        if self.text_restore_dialog is not None and self.text_restore_dialog.window.winfo_exists() and not self.text_restore_dialog.close():return False
        if self.region_request is not None:
            self.status.set("请等待已授权的接口请求结束后再关闭。");return False
        if self.pptx is not None and self.pptx.window.winfo_exists() and not self.pptx.close():return False
        if xml(self.doc.root)!=self.saved_state and not messagebox.askyesno("关闭编辑器","关闭当前编辑会话？未保存的修改将丢失。",parent=self.window):return False
        if self.asset_panel is not None and not self.asset_panel.close():return False
        self.window.destroy()
        self.photos=[None,None]
        if self.previous_grab is not None and self.previous_grab.winfo_exists():self.previous_grab.grab_set()
        return True
