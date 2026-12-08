"""Local path-only preferences and a single runtime status panel."""
import json,os,shutil,tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox

FIELDS=("cell_checkout","cell_python","free_checkout","free_home","codex")

def discover_root(anchor, *, component=None, environ=None, home=None):
    """Path-only discovery; Cell does not require a Free-Svg installation."""
    if component not in (None,"cell","free"):raise ValueError("Unknown runtime component")
    env=os.environ if environ is None else environ
    configured=env.get("VECTORSTUDIO_RUNTIME_ROOT")
    candidates=[Path(configured).expanduser()] if configured else []
    candidates.extend(p/"VectorStudio-Runtimes" for p in Path(anchor).resolve().parents)
    candidates.append(Path(home if home is not None else Path.home())/"VectorStudio-Runtimes")
    fallback=None
    rel="Scripts/python.exe" if os.name=="nt" else "bin/python"
    for index,candidate in enumerate(candidates):
        cell=existing(candidate/"cell-su7free"/"app.py","file")
        free=existing(candidate/"Free-Svg"/"scripts"/"local_runtime.py","file")
        if not ((component=="cell" and cell) or (component=="free" and free) or (component is None and (cell or free))):
            continue
        # An explicit root is intentional. Among automatic roots, prefer
        # an entire runtime rather than a bare checkout that masks it.
        if configured and index==0:return candidate
        cell_ready=cell and existing(candidate/"cell-python"/rel,"file")
        free_ready=free and existing(candidate/"free-svg-home"/"venvs/free-svg"/rel,"file")
        if (component=="cell" and cell_ready) or (component=="free" and free_ready) or (component is None and (cell_ready or free_ready)):
            return candidate
        if fallback is None:fallback=candidate
    return fallback

def merge_discovered(detected,saved):
    """Nonempty manual preferences win; blank means auto-detect on startup."""
    return {k:saved.get(k) or detected.get(k,"") for k in FIELDS}
def config_path():
    base=Path(os.environ.get("APPDATA" if os.name=="nt" else "XDG_CONFIG_HOME",str(Path.home()/".config")))
    return base/"VectorStudioPro"/"local-runtimes.json"

def validate(values):
    if not isinstance(values,dict) or set(values)!=set(FIELDS):raise ValueError("Invalid runtime preferences")
    result={}
    for k,v in values.items():
        if not isinstance(v,str) or len(v)>4096 or any(ord(c)<32 for c in v):raise ValueError("Invalid local path")
        if v and not Path(v).expanduser().is_absolute():raise ValueError("Please choose absolute paths")
        result[k]=str(Path(v).expanduser()) if v else ""
    return result

def load(path=None):
    p=Path(path or config_path())
    if not p.exists():return {}
    with p.open("rb") as f:raw=f.read(32769)
    if len(raw)>32768:raise ValueError("Runtime settings too large")
    obj=json.loads(raw.decode("utf-8"))
    if not isinstance(obj,dict) or set(obj)!={"version","paths"} or type(obj["version"]) is not int or obj["version"]!=1:raise ValueError("Invalid runtime settings version")
    return validate(obj["paths"])

def save(values,path=None):
    values=validate(values);p=Path(path or config_path())
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=p.parent,prefix=".vs-runtime-") as folder:
        tmp=Path(folder)/"settings.json"
        tmp.write_text(json.dumps({"version":1,"paths":values},ensure_ascii=False,indent=2),encoding="utf-8")
        os.chmod(tmp,0o600);os.replace(tmp,p)
    return p

def cell_python_candidates(checkout):
    """Find conventional local venvs without executing or downloading anything."""
    if not checkout:return []
    folder=Path(checkout).expanduser()
    rel="Scripts/python.exe" if os.name=="nt" else "bin/python"
    return [folder.parent/"cell-python"/rel,folder/".venv"/rel,folder/"venv"/rel]

def free_python(values):
    home=values.get("free_home")
    return Path(home)/"venvs/free-svg"/("Scripts/python.exe" if os.name=="nt" else "bin/python") if home else None

def existing(value,kind):
    if not value:return False
    try:return Path(value).is_dir() if kind=="dir" else Path(value).is_file()
    except OSError:return False

def status(values):
    free=values.get("free_checkout","")
    fp=free_python(values)
    codex=values.get("codex","")
    cell=values.get("cell_checkout","")
    return {"offline":True,
        "cell":bool(cell and existing(Path(cell)/"app.py","file") and existing(values.get("cell_python"),"file")),
        "ocr":bool(free and existing(Path(free)/"scripts/prepare_ocr.py","file") and fp and fp.is_file()),
        "codex":bool(existing(codex,"file") and (os.name!="nt" or Path(codex).suffix.lower()==".exe"))}

class RuntimeDialog:
    def __init__(self,parent,values,on_apply):
        self.window=w=tk.Toplevel(parent);w.title("VectorStudio Pro · 运行环境");w.transient(parent)
        w.geometry("760x570");w.minsize(600,450)
        self.vars={k:tk.StringVar(w,values.get(k,"")) for k in FIELDS}
        body=ttk.Frame(w,padding=18);body.pack(fill="both",expand=True)
        ttk.Label(body,text="运行环境与 AI 设置",style="Title.TLabel").pack(anchor="w")
        ttk.Label(body,text="基础复刻可离线使用。可选组件未安装时，不影响打开 SVG 和基本编辑。",wraplength=680).pack(anchor="w",pady=(4,10))
        for title,items in (("高保真 Cell 引擎",(("cell_checkout","源码目录","dir"),("cell_python","Python 程序","file"))),
                            ("离线 OCR",(("free_checkout","Free-Svg 源码","dir"),("free_home","运行目录","dir"))),
                            ("Codex 语义重建",(("codex","原生 Codex 程序","file"),))):
            frame=ttk.LabelFrame(body,text=title,padding=8);frame.pack(fill="x",pady=4);frame.columnconfigure(1,weight=1)
            for i,(k,label,kind) in enumerate(items):
                ttk.Label(frame,text=label,width=15).grid(row=i,column=0,sticky="w",pady=2)
                ttk.Entry(frame,textvariable=self.vars[k]).grid(row=i,column=1,sticky="ew",padx=5)
                def choose(key=k,typ=kind):
                    f=filedialog.askdirectory if typ=="dir" else filedialog.askopenfilename
                    path=f(parent=w)
                    if path:
                        self.vars[key].set(path)
                        if key=="cell_checkout" and not self.vars["cell_python"].get().strip():
                            match=next((p for p in cell_python_candidates(path) if existing(p,"file")),None)
                            if match:self.vars["cell_python"].set(str(match))
                        self.refresh()
                ttk.Button(frame,text="浏览…",command=choose).grid(row=i,column=2)
        self.summary=tk.StringVar(w);ttk.Label(body,textvariable=self.summary,wraplength=680,justify="left").pack(fill="x",pady=6)
        ttk.Label(body,text="留空的路径将在下次启动时自动查找；手动填写的路径优先。仅检查文件结构，实际版本、依赖和 Codex 登录仍需验证。不会自动下载或保存密钥。",style="Muted.TLabel",wraplength=680).pack(anchor="w")
        bar=ttk.Frame(body);bar.pack(side="bottom",fill="x",pady=(8,0))
        ttk.Button(bar,text="刷新检查",command=self.refresh).pack(side="left")
        ttk.Button(bar,text="取消",command=w.destroy).pack(side="right")
        def apply():
            try:
                data=validate(self.values());save(data);on_apply(data)
            except (OSError,ValueError) as exc:messagebox.showerror("设置未保存",str(exc)[:400],parent=w);return
            w.destroy()
        ttk.Button(bar,text="保存设置",command=apply,style="Primary.TButton").pack(side="right",padx=6)
        for v in self.vars.values():v.trace_add("write",lambda *_:self.refresh())
        self.refresh()
    def values(self):return {k:v.get().strip() for k,v in self.vars.items()}
    def refresh(self):
        s=status(self.values())
        self.summary.set("基础离线复刻：内置\n"+"  ·  ".join(f"{label}：{'路径已找到' if s[key] else '尚未配置'}" for key,label in (("cell","Cell"),("ocr","OCR"),("codex","Codex"))))
