"""Inspect actual reconstruction differences, not scientific semantic accuracy."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog,ttk
from PIL import Image,ImageTk
from .fusion import metrics,heatmap,full_resolution_metrics

def save_new(path,suffix,writer):
    path=Path(path)
    if path.suffix.lower()!=suffix or path.exists() or path.is_symlink():
        raise ValueError("Choose a new "+suffix+" file")
    with TemporaryDirectory(prefix=".vs-quality-",dir=path.parent) as tmp:
        staged=Path(tmp)/("report"+suffix);writer(staged);os.link(staged,path)

class QualityDialog:
    def __init__(self,parent,original,candidate,*,fusion=None,stage="final SVG",stem="diagram"):
        self.stem=stem
        self.report={"schema":"vectorstudio-quality/1","stage":stage,
                     "current_render":metrics(original,candidate),"candidate_selection":deepcopy(fusion),
                     "semantic_accuracy_verified":False,"human_review_required":True,
                     "heatmap_scale":"white=0 difference; red=255 maximum channel or alpha difference"}
        self.report["full_resolution"]=full_resolution_metrics(original,candidate)
        self.heat=heatmap(original,candidate)
        self.window=w=tk.Toplevel(parent);self.previous_grab=parent.grab_current()
        w.title("重建质量与差异热图");w.geometry("870x700");w.minsize(660,480)
        w.transient(parent);w.protocol("WM_DELETE_WINDOW",self.close)
        m=self.report["current_render"]
        ttk.Label(w,text=f"当前 {stage}｜SSIM {m['ssim']:.4f}｜RGB MAE {m['rgb_mae']:.3f}/255｜ΔE00 {m['delta_e00_mean']:.3f}",padding=8,wraplength=800).pack(fill="x")
        full=self.report["full_resolution"]
        ttk.Label(w,text=f"原尺寸 {full['full_resolution_size'][0]}×{full['full_resolution_size'][1]}：SSIM {full['full_resolution_rgb_ssim']:.6f}；MAE {full['full_resolution_rgb_mae']:.4f}/255",padding=5).pack(fill="x")
        ttk.Label(w,text=f"前景误差 {m['foreground_mae']:.3f}/255；边缘误差 {m['edge_mae']:.4f}；透明度误差 {m['alpha_mae']:.3f}/255。",padding=6,wraplength=800).pack(fill="x")
        canvas=tk.Canvas(w,bg="#eeeeee",height=300,highlightthickness=0)
        canvas.pack(fill="both",expand=True,padx=8)
        self.photo=None
        def draw(_event=None):
            im=self.heat.copy();im.thumbnail((max(1,canvas.winfo_width()-12),max(1,canvas.winfo_height()-12)),Image.Resampling.LANCZOS)
            self.photo=ImageTk.PhotoImage(im,master=w);canvas.delete("all")
            canvas.create_image(canvas.winfo_width()/2,canvas.winfo_height()/2,image=self.photo)
        canvas.bind("<Configure>",draw)
        ttk.Label(w,text="白色 = 无差异；红色 = 最大差异。固定色标 0–255；仅供人工排查。",padding=6).pack(fill="x")
        if fusion:
            ttk.Label(w,text="候选排行（OCR模式下为去字几何，不等同于最终整图）",padding=5,wraplength=800).pack(fill="x")
            cols=("candidate","status","ssim","loss","paths","seconds")
            tree=ttk.Treeview(w,columns=cols,show="headings",height=4)
            for col,title,width in zip(cols,("候选","状态","SSIM","损失","路径命令","秒"),(160,90,85,90,110,80)):
                tree.heading(col,text=title);tree.column(col,width=width,anchor="center")
            tree.pack(fill="x",padx=8)
            for r in fusion["candidates"]:
                name=r["candidate"]+(" ★" if r["candidate"]==fusion["winner"] else "")
                tree.insert("","end",values=(name,r["status"],r.get("ssim","—"),r.get("visual_loss","—"),r.get("path_commands","—"),r.get("elapsed_seconds","—")))
        buttons=ttk.Frame(w,padding=8);buttons.pack(fill="x")
        ttk.Button(buttons,text="保存热图 PNG",command=self.save_heat).pack(side="left",padx=3)
        ttk.Button(buttons,text="保存质量 JSON",command=self.save_report).pack(side="left",padx=3)
        ttk.Button(buttons,text="关闭",command=self.close).pack(side="right")
        self.status=tk.StringVar(w,"指标不是科学准确率。请核查文字、上下标、抑制符号与连接关系。")
        ttk.Label(w,textvariable=self.status,padding=6,wraplength=800).pack(fill="x")
        w.grab_set()

    def save_heat(self):
        self._save(".png",lambda p:self.heat.save(p,format="PNG"))

    def save_report(self):
        self._save(".json",lambda p:p.write_text(json.dumps(self.report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8"))

    def _save(self,suffix,writer):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=suffix,
                    initialfile=self.stem+"-quality"+suffix,filetypes=[("质量报告","*"+suffix)],confirmoverwrite=False)
        if not path:return
        try:save_new(path,suffix,writer);self.status.set("已保存 "+Path(path).name)
        except (OSError,ValueError) as exc:self.status.set(f"未保存：{exc}")

    def close(self):
        self.window.destroy();self.photo=None
        if self.previous_grab is not None and self.previous_grab.winfo_exists():self.previous_grab.grab_set()
