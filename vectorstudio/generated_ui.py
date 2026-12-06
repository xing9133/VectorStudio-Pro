"""Local generated artwork review dialog; no paid or remote actions."""
import tkinter as tk
from tkinter import ttk,filedialog,simpledialog,messagebox
from PIL import Image,ImageTk
from .generated_vault import Vault,PROVIDERS
from .asset_library import Library

class VaultDialog:
    def __init__(self,parent,library=None):
        self.vault=Vault(library or Library());self.window=w=tk.Toplevel(parent)
        w.title("生成素材仓库 · Generated Asset Vault");w.geometry("1050x720");w.transient(parent)
        self.query=tk.StringVar(w,"");self.status=tk.StringVar(w,"位图仅作为参考；审核后的有效 SVG 才进入正式素材库。")
        top=ttk.Frame(w,padding=8);top.pack(fill="x")
        ttk.Entry(top,textvariable=self.query,width=35).pack(side="left")
        ttk.Button(top,text="搜索 / 刷新",command=self.refresh).pack(side="left",padx=4)
        ttk.Button(top,text="登记生成任务",command=self.reserve).pack(side="left",padx=4)
        ttk.Button(top,text="重建已关闭任务",command=self.retry).pack(side="left",padx=4)
        ttk.Button(top,text="查找相似原图",command=self.find_similar).pack(side="left",padx=4)
        main=ttk.Panedwindow(w,orient="horizontal");main.pack(fill="both",expand=True,padx=8)
        left=ttk.Frame(main);right=ttk.Frame(main,padding=8);main.add(left,weight=3);main.add(right,weight=2)
        cols=("job","query","source","state","review")
        self.tree=ttk.Treeview(left,columns=cols,show="headings",selectmode="browse")
        for k,label,width in zip(cols,("任务","检索词","来源","任务状态","审核"),(55,175,105,90,90)):
            self.tree.heading(k,text=label);self.tree.column(k,width=width,minwidth=45)
        scroll=ttk.Scrollbar(left,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",lambda _:self.selected())
        self.preview=ttk.Label(right,text="预览");self.preview.pack(pady=6)
        self.info=tk.Text(right,height=15,wrap="word",state="disabled");self.info.pack(fill="both",expand=True)
        bar=ttk.Frame(w,padding=8);bar.pack(fill="x")
        for label,fn in (("导入原图",self.add),("关联重建 SVG",self.attach),("查看原图路径",self.raw_path),
                          ("审核通过 / 入库",lambda:self.review("approve")),("拒绝",lambda:self.review("reject")),
                          ("需重绘",lambda:self.review("revise")),("标记重复",lambda:self.review("duplicate"))):
            ttk.Button(bar,text=label,command=fn).pack(side="left",padx=3)
        ttk.Label(w,textvariable=self.status,wraplength=1000).pack(anchor="w",padx=8,pady=4)
        self.records={};self.photo=None;self.refresh()
    def error(self,exc):messagebox.showerror("操作未完成",str(exc)[:500],parent=self.window)
    def refresh(self):
        try:
            rows=self.vault.rows(self.query.get(),limit=500)
            self.tree.delete(*self.tree.get_children());self.records={}
            for i,r in enumerate(rows):
                key=str(i);self.records[key]=r
                self.tree.insert("","end",iid=key,values=(r["job_id"],r["query"],r["provider"],r["job_state"],r["review_state"] or "—"))
            self.status.set(f"显示 {len(rows)} 条任务/候选记录（最多500条）；本地数据。")
            self.selected()
        except Exception as exc:self.error(exc)
    def current(self):
        ids=self.tree.selection()
        if not ids:raise ValueError("请选择任务或候选素材")
        return self.records[ids[0]]
    def selected(self):
        try:r=self.current()
        except ValueError:
            self.preview.configure(image="",text="请选择素材");self.photo=None;return
        key=r.get("vector_hash") or r.get("raw_hash")
        self.photo=None;self.preview.configure(image="",text="尚无预览")
        if key:
            try:
                with Image.open(self.vault.root/"thumb"/(key+".png")) as im:self.photo=ImageTk.PhotoImage(im.copy(),master=self.window)
                self.preview.configure(image=self.photo,text="")
            except Exception:pass
        self.info.configure(state="normal");self.info.delete("1.0","end")
        self.info.insert("1.0","\n".join(f"{k}: {v}" for k,v in r.items() if v is not None))
        self.info.configure(state="disabled")
    def find_similar(self):
        try:
            from .generated_visual_index import index,similar
            row=self.current();key=row["raw_hash"]
            if not key:raise ValueError("请选择已经缓存的原图")
            report=index(self.vault,limit=500)
            matches=similar(self.vault,key)
            if not matches:
                self.status.set("当前已索引范围没有近似候选；不代表全部素材库没有匹配。");return
            w=tk.Toplevel(self.window);w.title("近似原图候选（需人工核对）")
            ttk.Label(w,text="相似度仅用于提示，不代表同一生物学结构或发表授权。").pack()
            photos=[]
            for i,m in enumerate(matches[:8]):
                box=ttk.Frame(w,padding=4);box.pack(side="left")
                with Image.open(self.vault.root/"thumb"/(m["hash"]+".png")) as im:
                    im.thumbnail((120,120));photo=ImageTk.PhotoImage(im.copy(),master=w)
                photos.append(photo);ttk.Label(box,image=photo).pack()
                ttk.Label(box,text="距离 "+str(m["distance"])).pack()
                ttk.Label(box,text=m["hash"][:12]).pack()
            w.photos=photos
        except Exception as exc:self.error(exc)
    def reserve(self):
        q=simpledialog.askstring("生成任务","检索词（保留形态、视角限定）",parent=self.window)
        if not q:return
        provider=simpledialog.askstring("来源","输入 "+", ".join(PROVIDERS),initialvalue="chatgpt_web",parent=self.window)
        if not provider:return
        prompt=simpledialog.askstring("提示词","生成提示词",initialvalue=q,parent=self.window)
        if not prompt:return
        try:
            result=self.vault.reserve(q,prompt,provider)
            self.refresh();self.status.set("任务 "+str(result["id"])+(" 已登记" if result["created"] else " 已存在，未新建"))
        except Exception as exc:self.error(exc)
    def retry(self):
        try:
            r=self.current()
            if r["job_state"] not in {"rejected","revise"}:raise ValueError("仅关闭的拒绝/需重绘任务可重建；未知提交状态不可重复发单")
            if not messagebox.askyesno("重新登记","保留历史；重新登记不会自动调用生成接口。确认？",parent=self.window):return
            result=self.vault.reserve(r["query"],r["prompt"],r["provider"],r["style"],retry=True)
            self.refresh();self.status.set("任务 "+str(result["id"])+"；未发出网络请求。")
        except Exception as exc:self.error(exc)
    def add(self):
        try:
            r=self.current();path=filedialog.askopenfilename(parent=self.window,filetypes=[("Artwork","*.png *.jpg *.jpeg *.webp *.svg")])
            if path:self.vault.add_file(r["job_id"],path);self.refresh()
        except Exception as exc:self.error(exc)
    def attach(self):
        try:
            r=self.current()
            if r["candidate_id"] is None:raise ValueError("请选择已经导入的候选")
            path=filedialog.askopenfilename(parent=self.window,filetypes=[("SVG","*.svg")])
            if path:self.vault.attach_vector(r["candidate_id"],path);self.refresh()
        except Exception as exc:self.error(exc)
    def raw_path(self):
        try:
            r=self.current();p=self.vault.get_blob(r["raw_hash"])
            self.window.clipboard_clear();self.window.clipboard_append(str(p))
            self.status.set("已复制经哈希校验的原始文件路径，可用于现有复刻引擎。")
        except Exception as exc:self.error(exc)
    def review(self,action):
        try:
            r=self.current()
            if r["candidate_id"] is None:raise ValueError("请选择候选")
            note=simpledialog.askstring("审核备注","可填写生物学形态、风格、来源和权利核查情况",parent=self.window)
            if note is None:return
            confirmed=action!="approve" or messagebox.askyesno("审核确认","确认已核对生物学身份、矢量结果与使用权利？入库并不等于期刊发表许可。",parent=self.window)
            if not confirmed:return
            result=self.vault.review(r["candidate_id"],action,note=note,confirmed=confirmed)
            self.refresh();self.status.set("审核状态："+result["state"]+"；发表前仍需核对期刊政策。")
        except Exception as exc:self.error(exc)
