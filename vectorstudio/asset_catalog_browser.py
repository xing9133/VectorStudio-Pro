"""Desktop browser for the public, locally cached BioCartoon catalog."""
import tkinter as tk
from tkinter import ttk,messagebox,simpledialog
from concurrent.futures import ThreadPoolExecutor
from PIL import ImageTk
from . import asset_biocartoon as catalog

class CatalogBrowser:
    def __init__(self,panel):
        self.panel=panel;self.library=panel.library
        self.path=self.library.root/"catalogs"/"biocartoon.sqlite"
        self.window=w=tk.Toplevel(panel.editor.window)
        w.title("AssetHub · BioCartoon 科研素材目录")
        w.geometry("900x560");w.minsize(640,360)
        self.previous_grab=w.grab_current()
        w.transient(panel.editor.window);w.protocol("WM_DELETE_WINDOW",self.close)
        self.query=tk.StringVar(w);self.source=tk.StringVar(w,"全部")
        self.svg_only=tk.BooleanVar(w,False);self.offset=0;self.rows={}
        self.status=tk.StringVar(w)
        self.preview_pool=ThreadPoolExecutor(max_workers=1);self.preview_future=None;self.preview_timer=None;self.photo=None
        bar=ttk.Frame(w,padding=6);bar.pack(fill="x")
        entry=ttk.Entry(bar,textvariable=self.query);entry.pack(side="left",fill="x",expand=True)
        entry.bind("<Return>",lambda _:self.refresh(True))
        self.sources=ttk.Combobox(bar,textvariable=self.source,state="readonly",width=15)
        self.sources.pack(side="left",padx=4)
        self.sources.bind("<<ComboboxSelected>>",lambda _:self.refresh(True))
        ttk.Checkbutton(bar,text="仅 SVG",variable=self.svg_only,command=lambda:self.refresh(True)).pack(side="left")
        ttk.Button(bar,text="检索",command=lambda:self.refresh(True)).pack(side="left")
        ttk.Button(bar,text="同步目录…",command=self.sync).pack(side="left")
        body=ttk.Frame(w,padding=6);body.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(body,columns=("source","name","format","license"),show="headings",selectmode="extended")
        for col,title,width in (("source","来源",120),("name","名称",320),("format","原始格式",85),("license","许可记录",150)):
            self.tree.heading(col,text=title);self.tree.column(col,width=width)
        preview=ttk.Frame(body,width=180,padding=4);preview.pack(side="right",fill="y")
        self.preview_label=ttk.Label(preview,text="选中素材后预览",wraplength=170);self.preview_label.pack(pady=8)
        self.preview_button=ttk.Button(preview,text="加载图片预览",command=self.load_preview);self.preview_button.pack()
        scroll=ttk.Scrollbar(body,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        self.tree.bind("<Double-1>",lambda _:self.details())
        nav=ttk.Frame(w,padding=6);nav.pack(fill="x")
        ttk.Button(nav,text="上页",command=lambda:self.page(-1)).pack(side="left")
        ttk.Button(nav,text="下页",command=lambda:self.page(1)).pack(side="left")
        ttk.Button(nav,text="查看来源及许可",command=self.details).pack(side="left",padx=4)
        ttk.Button(nav,text="下载选中 SVG",command=self.import_selected).pack(side="right")
        ttk.Button(nav,text="下载本页 SVG",command=self.import_page).pack(side="right",padx=4)
        ttk.Button(nav,text="整库分批入库…",command=self.bulk_import).pack(side="right",padx=4)
        ttk.Label(w,textvariable=self.status,padding=6,wraplength=850).pack(fill="x")
        self.refresh_sources();self.refresh(True);w.grab_set()

    def close(self):
        if self.preview_timer is not None:self.window.after_cancel(self.preview_timer);self.preview_timer=None
        self.preview_pool.shutdown(wait=False,cancel_futures=True)
        self.window.destroy()
        if self.previous_grab is not None and self.previous_grab.winfo_exists():self.previous_grab.grab_set()

    def refresh_sources(self):
        if not self.path.exists():self.sources.configure(values=["全部"]);return
        try:
            info=catalog.counts(self.path)
            self.sources.configure(values=["全部"]+[r["source"] for r in info["sources"]])
        except Exception as exc:self.status.set(str(exc))

    def refresh(self,reset=False):
        if reset:self.offset=0
        self.tree.delete(*self.tree.get_children());self.rows={}
        if not self.path.exists():
            self.status.set("尚未同步目录；同步只下载公开索引，不下载全部图片。");return
        try:
            source="" if self.source.get()=="全部" else self.source.get()
            rows=catalog.search(self.path,self.query.get(),source,limit=100,offset=self.offset,svg_only=self.svg_only.get())
            if not rows and self.offset:
                self.offset=max(0,self.offset-100);return self.refresh()
            for r in rows:
                key=r["id"];self.rows[key]=r
                self.tree.insert("","end",iid=key,values=(r["source_name"] or r["source"],r["title"],"SVG" if r["svg_key"] else "PNG/目录",r["license"] or "未登记"))
            self.status.set(f"第 {self.offset//100+1} 页 · {len(rows)} 条目录记录。仅通过验证的 SVG 进入可编辑素材库。")
        except Exception as exc:self.status.set("目录读取失败："+str(exc))

    def page(self,direction):
        self.offset=max(0,min(100000,self.offset+100*direction));self.refresh()

    def load_preview(self):
        keys=self.tree.selection()
        if not keys or self.preview_future is not None:return
        key=keys[0]
        self.preview_label.configure(image="",text="加载预览…");self.photo=None
        self.preview_button.configure(state="disabled")
        self.preview_future=self.preview_pool.submit(catalog.preview_png,self.path,self.library,key,consent=True)
        self.preview_timer=self.window.after(80,self.poll_preview)

    def poll_preview(self):
        self.preview_timer=None
        if not self.preview_future.done():
            self.preview_timer=self.window.after(80,self.poll_preview);return
        future,self.preview_future=self.preview_future,None
        try:
            im=future.result();im.thumbnail((170,170))
            self.photo=ImageTk.PhotoImage(im,master=self.window)
            self.preview_label.configure(image=self.photo,text="")
        except Exception as exc:self.preview_label.configure(image="",text="预览失败："+str(exc)[:100])
        finally:self.preview_button.configure(state="normal")

    def details(self):
        keys=self.tree.selection()
        if not keys:return
        r=self.rows[keys[0]]
        messagebox.showinfo("来源及许可","\n".join(str(r[k] or "未登记") for k in ("title","source_name","author","credit","license","source_url")),parent=self.window)

    def sync(self):
        if self.panel.future is not None:self.status.set("已有素材任务在运行。");return
        if not messagebox.askyesno("同步公开目录","从 BioCartoon 下载公开素材索引；不上传个人数据。继续？",parent=self.window):return
        self.close();self.panel.start(lambda:catalog.refresh(self.library,consent=True))

    def import_selected(self):
        self.do_import([k for k in self.tree.selection() if self.rows[k]["svg_key"]])

    def import_page(self):
        self.do_import([k for k,r in self.rows.items() if r["svg_key"]])

    def bulk_import(self):
        if self.panel.future is not None:self.status.set("已有素材任务在运行。");return
        source=self.source.get()
        if source=="全部":
            self.status.set("请先选择一个素材来源，再分批导入。");return
        limit=simpledialog.askinteger("分批导入","本批处理上限（1–2000，支持下次继续）",initialvalue=200,minvalue=1,maxvalue=2000,parent=self.window)
        if limit is None:return
        if not messagebox.askyesno("整库分批导入",f"从 {source} 下载最多 {limit} 个尚未处理的 SVG 候选并保存进度。仅兼容矢量入库，原始文件缓存在本地。继续？",parent=self.window):return
        from .asset_bulk import run
        self.close()
        def job():
            r=run(self.path,self.library,source,limit=limit,consent=True)
            return dict(r,scanned=r["attempted"],truncated=bool(r["remaining"]),errors=[{"name":a["id"],"reason":a["reason"]} for a in r["errors"]])
        self.panel.start(job)

    def do_import(self,keys):
        if not keys:self.status.set("未选中有 SVG 下载项的记录。PNG 条目仍可检索。");return
        if self.panel.future is not None:self.status.set("已有素材任务在运行。");return
        if not messagebox.askyesno("批量导入",f"下载并验证 {len(keys)} 个 SVG；保留原始缓存及授权记录，不兼容项不伪装为矢量。继续？",parent=self.window):return
        self.close();self.panel.start(lambda:catalog.import_batch(self.path,self.library,keys,consent=True))
