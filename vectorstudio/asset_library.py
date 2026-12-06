"""Local-only managed SVG library, exact content deduplication and thumbnails."""
import os,sqlite3,tempfile
from contextlib import contextmanager
from pathlib import Path
from .ai_profiles import config_path
from .asset_svg import normalize,digest,MAX_ASSET

MAX_SCAN=10000
def default_root():return config_path().parent/"AssetHub"

class Library:
    def __init__(self,root=None):
        self.root=Path(root or default_root())
        self.root.mkdir(parents=True,exist_ok=True)
        self.assets=self.root/"svg";self.thumbs=self.root/"thumb"
        self.assets.mkdir(exist_ok=True);self.thumbs.mkdir(exist_ok=True)
        self.db=self.root/"index.sqlite3"
        with self.connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS assets(
                id TEXT PRIMARY KEY,name TEXT NOT NULL,category TEXT NOT NULL,tags TEXT NOT NULL,
                provenance TEXT NOT NULL,license TEXT NOT NULL, favorite INTEGER DEFAULT 0)""")
            c.execute("""CREATE TABLE IF NOT EXISTS sources(
                id TEXT NOT NULL,provenance TEXT NOT NULL,license TEXT NOT NULL,
                PRIMARY KEY(id,provenance,license))""")
            c.execute("INSERT OR IGNORE INTO sources SELECT id,provenance,license FROM assets")
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.db,timeout=10);c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()
    def _path(self,key,suffix,folder):
        if len(key)!=64 or any(x not in "0123456789abcdef" for x in key):raise ValueError("Invalid asset ID")
        return folder/(key+suffix)
    def get(self,key):
        p=self._path(key,".svg",self.assets)
        with p.open("rb") as stream:data=stream.read(MAX_ASSET+1)
        if len(data)>MAX_ASSET or digest(data)!=key:raise ValueError("Asset cache changed")
        return data
    def thumbnail(self,key):return self._path(key,".png",self.thumbs)
    def add(self,data,name,category="个人素材",tags="",provenance="Local user import",license="Unknown; user must verify"):
        fields=(name,category,tags,provenance,license)
        if any(not isinstance(x,str) or len(x)>512 or any(ord(c)<32 for c in x) for x in fields) or not name.strip():raise ValueError("Invalid asset metadata")
        normalized,im=normalize(data);key=digest(normalized)
        with self.connect() as c:
            if c.execute("SELECT 1 FROM assets WHERE id=?",(key,)).fetchone():
                c.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?)",(key,provenance,license))
                return key,False
            # Stage each immutable cache file atomically; no original path stored.
            with tempfile.TemporaryDirectory(dir=self.root,prefix=".vs-asset-") as tmp:
                svg=Path(tmp)/"asset.svg";svg.write_bytes(normalized)
                png=Path(tmp)/"thumb.png";im.thumbnail((128,128));im.save(png,format="PNG")
                os.replace(svg,self._path(key,".svg",self.assets));os.replace(png,self.thumbnail(key))
            c.execute("INSERT OR IGNORE INTO assets(id,name,category,tags,provenance,license) VALUES(?,?,?,?,?,?)",(key,*fields))
            c.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?)",(key,provenance,license))
        return key,True
    def sources(self,key):
        self._path(key,".svg",self.assets)
        with self.connect() as c:return [dict(r) for r in c.execute("SELECT provenance,license FROM sources WHERE id=? ORDER BY provenance,license",(key,))]
    def scan(self,folder):
        folder=Path(folder).resolve(strict=True)
        if not folder.is_dir():raise ValueError("Choose a folder")
        report={"scanned":0,"added":0,"duplicates":0,"rejected":0,"errors":[],"truncated":False}
        for root,dirs,files in os.walk(folder,followlinks=False):
            dirs[:]=sorted(d for d in dirs if not (Path(root)/d).is_symlink())
            for filename in sorted(files):
                p=Path(root)/filename
                if p.suffix.lower()!=".svg" or p.is_symlink():continue
                if report["scanned"]>=MAX_SCAN:report["truncated"]=True;return report
                report["scanned"]+=1
                try:
                    with p.open("rb") as stream:data=stream.read(MAX_ASSET+1)
                    category=p.parent.name[:100] if p.parent!=folder else "个人素材"
                    _,new=self.add(data,p.stem[:200],category=category,tags=p.stem[:200])
                    report["added" if new else "duplicates"]+=1
                except Exception as exc:
                    report["rejected"]+=1
                    if len(report["errors"])<25:report["errors"].append({"name":p.name[:200],"reason":str(exc)[:160]})
        return report
    def search(self,query="",*,offset=0,limit=60):
        if not isinstance(query,str) or len(query)>200 or not 0<=offset<=MAX_SCAN*10 or not 1<=limit<=200:raise ValueError("Invalid search")
        tokens=query.casefold().split()[:12]
        # Escape LIKE wildcard characters. Parameterized SQL.
        terms=["%"+t.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%" for t in tokens]
        where=" AND ".join("(lower(name||' '||category||' '||tags) LIKE ? ESCAPE '\\')" for _ in terms) or "1"
        with self.connect() as c:return [dict(r) for r in c.execute("SELECT * FROM assets WHERE "+where+" ORDER BY favorite DESC, name COLLATE NOCASE,id LIMIT ? OFFSET ?",(*terms,limit,offset))]
    def update(self,key,*,name,category,tags,favorite):
        if any(not isinstance(x,str) or len(x)>512 or any(ord(c)<32 for c in x) for x in (name,category,tags)) or not name.strip():raise ValueError("Invalid asset metadata")
        with self.connect() as c:
            if c.execute("UPDATE assets SET name=?,category=?,tags=?,favorite=? WHERE id=?",(name,category,tags,int(bool(favorite)),key)).rowcount!=1:raise ValueError("Unknown asset")
