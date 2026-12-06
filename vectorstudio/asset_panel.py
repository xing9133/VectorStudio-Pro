"""AssetHub side pane. Local imports run in a worker; drag inserts actual paths."""
import tkinter as tk
from tkinter import ttk,filedialog,simpledialog,messagebox
from concurrent.futures import ThreadPoolExecutor
from PIL import Image,ImageTk
from .asset_library import Library
from .asset_starter import seed

class AssetPanel:
    def __init__(self,parent,editor,library=None):
        self.editor=editor;self.frame=ttk.Frame(parent,padding=4)
        self.library=library or Library();self.pool=ThreadPoolExecutor(max_workers=1)
        self.future=None;self.timer=None;self.closed=False;self.offset=0;self.drag_key=None;self.photos={}
        self.query=tk.StringVar(self.frame);self.notice=tk.StringVar(self.frame,"本地素材 · 拖到右侧画布")
        ttk.Label(self.frame,text="AssetHub 科研素材库").pack(anchor="w")
        search=ttk.Entry(self.frame,textvariable=self.query,width=22);search.pack(fill="x",pady=3)
        search.bind("<Return>",lambda _:self.refresh(reset=True))
        bar=ttk.Frame(self.frame);bar.pack(fill="x")
        self.import_button=ttk.Button(bar,text="导入目录…",command=self.import_folder);self.import_button.pack(side="left")
        self.ppt_button=ttk.Button(self.frame,text="导入 PPT / PPTX 素材…",command=self.import_pptx);self.ppt_button.pack(fill="x",pady=2)
        self.pack_button=ttk.Button(self.frame,text="下载完整 Bioicons 素材包…",command=self.download_pack);self.pack_button.pack(fill="x",pady=2)
        self.zip_button=ttk.Button(self.frame,text="导入 Bioicons ZIP…",command=self.import_pack);self.zip_button.pack(fill="x",pady=2)
        self.manifest_button=ttk.Button(self.frame,text="导入任意科研 SVG ZIP…",command=self.import_manifest);self.manifest_button.pack(fill="x",pady=2)
        self.servier_button=ttk.Button(self.frame,text="下载 Servier 官方素材…",command=self.download_servier);self.servier_button.pack(fill="x",pady=2)
        ttk.Button(bar,text="搜索",command=lambda:self.refresh(reset=True)).pack(side="left")
        self.catalog_button=ttk.Button(self.frame,text="BioCartoon 全来源素材目录…",command=self.open_catalog);self.catalog_button.pack(fill="x",pady=2)
        self.tree=ttk.Treeview(self.frame,show="tree",selectmode="browse",height=9)
        style=ttk.Style(self.frame);style.configure("AssetHub.Treeview",rowheight=64)
        self.tree.configure(style="AssetHub.Treeview")
        self.tree.pack(fill="both",expand=True,pady=4)
        self.tree.bind("<ButtonPress-1>",self.press)
        self.tree.bind("<ButtonRelease-1>",self.release)
        self.tree.bind("<Double-1>",lambda _:self.insert_center())
        nav=ttk.Frame(self.frame);nav.pack(fill="x")
        ttk.Button(nav,text="上页",command=lambda:self.page(-1)).pack(side="left")
        ttk.Button(nav,text="下页",command=lambda:self.page(1)).pack(side="left")
        ttk.Button(self.frame,text="插入选中素材",command=self.insert_center).pack(fill="x",pady=2)
        ttk.Button(self.frame,text="替换画布选中对象…",command=self.replace_selected).pack(fill="x",pady=2)
        ttk.Button(self.frame,text="分类 / 标签 / 收藏…",command=self.metadata).pack(fill="x",pady=2)
        ttk.Button(self.frame,text="素材来源及许可…",command=self.show_sources).pack(fill="x",pady=2)
        ttk.Label(self.frame,textvariable=self.notice,wraplength=190).pack(anchor="w")
        self.refresh()
        self.start(lambda:{"starter_added":seed(self.library)})
    def refresh(self,reset=False):
        if reset:self.offset=0
        rows=self.library.search(self.query.get(),offset=self.offset,limit=30)
        self.rows={r["id"]:r for r in rows}
        self.tree.delete(*self.tree.get_children());self.photos.clear()
        for row in rows:
            key=row["id"]
            pending=self.needs_review(self.library.sources(key))
            label=("⚠ 待核实 · " if pending else "")+("★ " if row["favorite"] else "")+row["name"]
            try:
                with Image.open(self.library.thumbnail(key)) as im:
                    im=im.convert("RGBA");im.thumbnail((58,58))
                    self.photos[key]=ImageTk.PhotoImage(im,master=self.frame)
                self.tree.insert("","end",iid=key,text=label,image=self.photos[key])
            except OSError:self.tree.insert("","end",iid=key,text=label+" [缩略图缺失]")
        self.notice.set(f"第 {self.offset//30+1} 页 · {len(rows)} 项；拖曳或双击插入。")
    def page(self,direction):
        old=self.offset;self.offset=max(0,self.offset+direction*30)
        if self.offset!=old:self.refresh()
        if not self.rows and self.offset>0:self.offset=old;self.refresh()
    def selected(self):
        keys=self.tree.selection();return keys[0] if keys else None
    def press(self,event):self.drag_key=self.tree.identify_row(event.y) or None
    def release(self,event):
        key=self.drag_key;self.drag_key=None
        if not key:return
        canvas=self.editor.views[1]
        x=event.x_root-canvas.winfo_rootx();y=event.y_root-canvas.winfo_rooty()
        if 0<=x<canvas.winfo_width() and 0<=y<canvas.winfo_height() and self.editor.mapping:
            ox,oy,sx,sy=self.editor.mapping;vx,vy,_,_=self.editor.doc.viewbox
            self.insert(key,(vx+(x-ox)/sx,vy+(y-oy)/sy))
    @staticmethod
    def needs_review(rows):
        return not rows or any(r["license"].startswith(("Review required:","Unknown")) for r in rows)

    def reviewed_sources(self,key):
        rows=self.library.sources(key)
        if self.needs_review(rows) and not messagebox.askyesno("素材授权待核实","该素材至少有一条未核实的来源或许可记录。你可以在本地草稿中试用；正式出版前应确认使用及修改权限。继续插入草稿？",parent=self.editor.window):
            return None
        return rows

    def insert(self,key,center=None):
        try:
            sources=self.reviewed_sources(key)
            if sources is not None:self.editor.insert_asset(self.library.get(key),center=center,sources=sources)
        except Exception as exc:self.notice.set("未插入："+str(exc))
    def insert_center(self):
        key=self.selected()
        if key:self.insert(key)
    def replace_selected(self):
        key=self.selected()
        if not key:return
        try:
            sources=self.reviewed_sources(key)
            if sources is not None:self.editor.replace_asset(self.library.get(key),sources=sources)
        except Exception as exc:self.notice.set("未替换："+str(exc))

    def metadata(self):
        key=self.selected()
        if not key:return
        row=self.rows[key]
        name=simpledialog.askstring("素材名称","名称",initialvalue=row["name"],parent=self.editor.window)
        if not name:return
        category=simpledialog.askstring("分类","分类",initialvalue=row["category"],parent=self.editor.window)
        if category is None:return
        tags=simpledialog.askstring("关键词","中英文关键词（空格分隔）",initialvalue=row["tags"],parent=self.editor.window)
        if tags is None:return
        favorite=messagebox.askyesno("收藏","加入收藏？",parent=self.editor.window)
        try:self.library.update(key,name=name,category=category,tags=tags,favorite=favorite);self.refresh()
        except Exception as exc:self.notice.set(str(exc))
    def import_folder(self):
        if self.future is not None:return
        folder=filedialog.askdirectory(parent=self.editor.window,title="选择本地 SVG 素材文件夹")
        if folder:self.start(lambda:self.library.scan(folder))
    def import_pptx(self):
        if self.future is not None:return
        path=filedialog.askopenfilename(parent=self.editor.window,filetypes=[("PowerPoint","*.ppt *.pptx")])
        if not path:return
        from pathlib import Path
        legacy=Path(path).suffix.lower()==".ppt"
        if legacy and not messagebox.askyesno("旧版 PPT","仅导入可信来源。将调用本机 LibreOffice 将旧版 PPT 转为临时 PPTX，不修改原文件，不调用在线转换服务。继续？",parent=self.editor.window):return
        from .asset_legacy_ppt import import_deck
        self.start(lambda:import_deck(path,self.library,trusted=legacy))

    def show_sources(self):
        key=self.selected()
        if not key:return
        rows=self.library.sources(key)
        messagebox.showinfo("来源与许可","\n\n".join(r["provenance"]+"\n"+r["license"] for r in rows) or "未登记来源",parent=self.editor.window)

    def download_pack(self):
        if self.future is not None:return
        if not messagebox.askyesno("Bioicons 官方素材包","从固定版本 GitHub 源下载一次官方 ZIP（最大384 MiB）；扫描全部分类和许可目录。未核实许可保留原记录并标记待核实。实际成功数以报告为准，缓存留在本机。不上传个人素材。开始下载？",parent=self.editor.window):return
        from .asset_store import download
        self.start(lambda:download(self.library,consent=True,core=False,include_unreviewed=True))

    def import_pack(self):
        if self.future is not None:return
        path=filedialog.askopenfilename(parent=self.editor.window,title="选择固定版本 Bioicons ZIP",filetypes=[("ZIP","*.zip")])
        if not path:return
        from .asset_store import import_archive
        self.start(lambda:import_archive(path,self.library,core=False,include_unreviewed=True))

    def open_catalog(self):
        if self.future is not None:return
        from .asset_catalog_browser import CatalogBrowser
        CatalogBrowser(self)

    def download_servier(self):
        if self.future is not None:return
        if not messagebox.askyesno("Servier 官方素材","从 Servier Medical Art 官方网站下载整套 PPTX 素材（约170 MB），在本机提取可编辑矢量并保存 CC BY 4.0 署名；不上传个人素材。继续？",parent=self.editor.window):return
        from .asset_servier import download
        self.start(lambda:download(self.library,consent=True))

    def import_manifest(self):
        if self.future is not None:return
        path=filedialog.askopenfilename(parent=self.editor.window,title="选择科研 SVG ZIP（Manifest 可选）",filetypes=[("ZIP","*.zip")])
        if not path:return
        from .asset_manifest_pack import import_manifest_pack
        self.start(lambda:import_manifest_pack(path,self.library,reviewed=False))

    def start(self,fn):
        if self.future is not None:return
        self.import_button.configure(state="disabled");self.ppt_button.configure(state="disabled");self.pack_button.configure(state="disabled");self.zip_button.configure(state="disabled");self.manifest_button.configure(state="disabled");self.servier_button.configure(state="disabled");self.catalog_button.configure(state="disabled");self.notice.set("正在本地索引素材…")
        self.future=self.pool.submit(fn);self.timer=self.frame.after(80,self.poll)
    def poll(self):
        self.timer=None
        if self.closed:return
        if not self.future.done():self.timer=self.frame.after(80,self.poll);return
        future,self.future=self.future,None
        try:
            r=future.result();self.refresh(reset=True)
            if "records" in r:self.notice.set(f"目录同步：{r['records']} 条记录，{r['svg_candidates']} 条 SVG 候选；重新打开 BioCartoon 目录浏览。")
            if "scanned" in r:
                self.notice.set(f"扫描 {r['scanned']}，新增 {r['added']}，重复 {r['duplicates']}，拒绝 {r['rejected']}"+("（达到上限）" if r["truncated"] else ""))
                if r.get("review_required_accepted"):self.notice.set(self.notice.get()+f"；待核实来源记录 {r['review_required_accepted']}")
                if r["errors"]:messagebox.showinfo("导入报告",self.notice.get()+"\n"+"\n".join(f"{a['name']}: {a['reason']}" for a in r["errors"][:8]),parent=self.editor.window)
        except Exception as exc:self.notice.set("索引未完成："+str(exc))
        finally:self.import_button.configure(state="normal");self.ppt_button.configure(state="normal");self.pack_button.configure(state="normal");self.zip_button.configure(state="normal");self.manifest_button.configure(state="normal");self.servier_button.configure(state="normal");self.catalog_button.configure(state="normal")
    def close(self):
        if self.future is not None and not self.future.done():
            self.notice.set("本地导入尚未结束。");return False
        self.closed=True
        if self.timer is not None:self.frame.after_cancel(self.timer);self.timer=None
        self.pool.shutdown(wait=False,cancel_futures=True)
        self.photos.clear();return True
