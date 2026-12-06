"""V3.5.19–20 local generated artwork vault; no network and no automatic publication approval.

Job identity preserves morphology qualifiers and style. Cross-provider reuse is
intentional; raw content hashes deduplicate bytes, not biological identities.
"""
import hashlib,io,json,os,re,sqlite3,tempfile,time
from pathlib import Path
from contextlib import contextmanager
from PIL import Image
from .asset_synonyms import groups,norm
from .asset_svg import MAX_ASSET
from .image_svg import accept_svg

PROVIDERS=("chatgpt_web","tt_image_2","tt_image_2.6","imported","image_svg")
MAX_RAW=24*1024*1024
ACTIVE=("pending","submitted","uncertain","generated","approved")
def sha(data):return hashlib.sha256(data).hexdigest()
def field(value,limit=200,empty=False):
    if not isinstance(value,str) or len(value)>limit or (not empty and not value.strip()) or any(ord(c)<32 for c in value):raise ValueError("Invalid metadata")
    return value.strip()
def canonical(query):
    # Keep each AND term; activated and ramified are NOT synonyms.
    return " ".join(sorted(" / ".join(sorted(g)) for g in groups(field(query))))
def key_for(query,style="scientific"):
    return sha(json.dumps([canonical(query),norm(field(style,80))],ensure_ascii=False).encode())
def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        p=Path(tmp)/"file";p.write_bytes(data);os.replace(p,path)
def read(path,limit):
    with Path(path).open("rb") as f:data=f.read(limit+1)
    if not data or len(data)>limit:raise ValueError("Invalid file size")
    return data
def inspect(data,suffix):
    if suffix==".svg":
        doc,report=accept_svg(data,purpose="asset")
        return "svg",doc.preview()
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in {"PNG","JPEG","WEBP"} or getattr(im,"n_frames",1)!=1 or im.width*im.height>16_000_000:
            raise ValueError("Unsupported or oversized artwork")
        fmt=im.format.lower();im.load();return fmt,im.convert("RGBA")

class Vault:
    def __init__(self,library):
        self.library=library;self.root=library.root/"generated_assets";self.root.mkdir(exist_ok=True)
        self.db=self.root/"vault.sqlite3"
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(
                id INTEGER PRIMARY KEY, concept_key TEXT NOT NULL, query TEXT NOT NULL,
                style TEXT NOT NULL, provider TEXT NOT NULL, prompt TEXT NOT NULL,
                prompt_hash TEXT NOT NULL, state TEXT NOT NULL, task_id TEXT,
                cost TEXT, created_at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS job_concept ON jobs(concept_key,state);
            CREATE TABLE IF NOT EXISTS blobs(
                hash TEXT PRIMARY KEY, format TEXT NOT NULL, width INTEGER NOT NULL,
                height INTEGER NOT NULL, created_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS candidates(
                id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id),
                raw_hash TEXT NOT NULL REFERENCES blobs(hash), vector_hash TEXT REFERENCES blobs(hash),
                state TEXT NOT NULL, asset_id TEXT, note TEXT NOT NULL DEFAULT '',
                UNIQUE(job_id,raw_hash));
            CREATE TABLE IF NOT EXISTS events(
                id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id),
                action TEXT NOT NULL, created_at REAL NOT NULL);
            """)
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.db,timeout=15);c.row_factory=sqlite3.Row
        try:
            c.execute("PRAGMA foreign_keys=ON")
            with c:yield c
        finally:c.close()
    def event(self,c,job,action):
        c.execute("INSERT INTO events(job_id,action,created_at) VALUES(?,?,?)",(job,action,time.time()))
    def lookup(self,query,style="scientific"):
        with self.connect() as c:
            rows=c.execute("SELECT id,query,style,provider,state,task_id,cost FROM jobs WHERE concept_key=? ORDER BY id DESC",(key_for(query,style),))
            return [dict(r) for r in rows]
    def approved(self,query,style="scientific"):
        """Retrieve reviewed SVGs by exact concept/style identity, even if
        AssetHub dedup kept a different display name for identical bytes."""
        with self.connect() as c:
            rows=c.execute("SELECT DISTINCT c.asset_id FROM candidates c JOIN jobs j ON j.id=c.job_id WHERE j.concept_key=? AND c.state='approved' AND c.asset_id IS NOT NULL ORDER BY c.asset_id",(key_for(query,style),)).fetchall()
        out=[]
        for row in rows:
            key=row["asset_id"]
            try:
                self.library.get(key)
                if self.library.sources(key):out.append(key)
            except (ValueError,OSError):continue
        return out
    def reserve(self,query,prompt,provider="chatgpt_web",style="scientific",*,retry=False):
        query=field(query);style=field(style,80)
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>16000:raise ValueError("Invalid prompt")
        if provider not in PROVIDERS:raise ValueError("Unknown source")
        key=key_for(query,style)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT id,state FROM jobs WHERE concept_key=? AND state IN ('pending','submitted','uncertain','generated','approved') ORDER BY id DESC LIMIT 1",(key,)).fetchone()
            if row:return {"id":row["id"],"state":row["state"],"created":False}
            prior=c.execute("SELECT id,state FROM jobs WHERE concept_key=? ORDER BY id DESC LIMIT 1",(key,)).fetchone()
            if prior and not retry:return {"id":prior["id"],"state":prior["state"],"created":False}
            job=c.execute("INSERT INTO jobs(concept_key,query,style,provider,prompt,prompt_hash,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (key,query,style,provider,prompt,sha(prompt.encode()),"pending",time.time())).lastrowid
            self.event(c,job,"reserve")
            return {"id":job,"state":"pending","created":True}
    def mark_submission(self,job,*,task_id=None,cost=None,uncertain=False):
        if task_id is not None:task_id=field(task_id,160)
        if cost is not None:cost=field(str(cost),80)
        if not uncertain and not task_id:raise ValueError("Task ID required")
        with self.connect() as c:
            if c.execute("UPDATE jobs SET state=?,task_id=?,cost=? WHERE id=? AND state IN ('pending','uncertain','submitted') AND provider='tt_image_2'",
                ("uncertain" if uncertain else "submitted",task_id,cost,job)).rowcount!=1:raise ValueError("Invalid job state or provider")
            self.event(c,job,"submission recorded")
    def blob(self,c,data,suffix):
        fmt,im=inspect(data,suffix);key=sha(data)
        dest=self.root/"raw"/(key+"."+fmt)
        if dest.exists():
            if sha(read(dest,MAX_RAW))!=key:raise ValueError("Cached bytes modified")
        else:atomic(dest,data)
        thumb=im.copy();thumb.thumbnail((256,256));buf=io.BytesIO();thumb.save(buf,format="PNG")
        atomic(self.root/"thumb"/(key+".png"),buf.getvalue())
        c.execute("INSERT OR IGNORE INTO blobs VALUES(?,?,?,?,?)",(key,fmt,im.width,im.height,time.time()))
        return key,fmt
    def add_file(self,job,path):
        path=Path(path);data=read(path,MAX_ASSET if path.suffix.lower()==".svg" else MAX_RAW)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()
            if not row or row["state"] not in ACTIVE:raise ValueError("Unknown or closed generation job")
            key,fmt=self.blob(c,data,path.suffix.lower())
            c.execute("INSERT OR IGNORE INTO candidates(job_id,raw_hash,vector_hash,state) VALUES(?,?,?,?)",(job,key,key if fmt=="svg" else None,"pending"))
            row=c.execute("SELECT id,state FROM candidates WHERE job_id=? AND raw_hash=?",(job,key)).fetchone()
            c.execute("UPDATE jobs SET state='generated' WHERE id=? AND state!='approved'",(job,))
            self.event(c,job,"cache file")
            return {"id":row["id"],"hash":key,"format":fmt,"state":row["state"]}
    def attach_vector(self,candidate,path):
        data=read(path,MAX_ASSET)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT job_id,state FROM candidates WHERE id=?",(candidate,)).fetchone()
            if not row or row["state"]!="pending":raise ValueError("Candidate not pending")
            key,fmt=self.blob(c,data,".svg")
            c.execute("UPDATE candidates SET vector_hash=? WHERE id=?",(key,candidate))
            self.event(c,row["job_id"],"attach vector")
            return key
    def get_blob(self,key):
        if not isinstance(key,str) or not re.fullmatch("[0-9a-f]{64}",key):raise ValueError("Invalid hash")
        with self.connect() as c:row=c.execute("SELECT format FROM blobs WHERE hash=?",(key,)).fetchone()
        if not row:raise ValueError("Unknown blob")
        p=self.root/"raw"/(key+"."+row["format"])
        if sha(read(p,MAX_RAW))!=key:raise ValueError("Cached file modified")
        return p
    def rows(self,query="",limit=200):
        query=field(query,empty=True)
        if not 1<=limit<=500:raise ValueError("Invalid limit")
        from .asset_synonyms import predicate
        where,terms=predicate(query,"lower(j.query||' '||j.style)")
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT j.id AS job_id,j.query,j.style,j.provider,j.state AS job_state,j.cost,j.task_id,j.created_at,j.prompt,c.id AS candidate_id,c.raw_hash,c.vector_hash,c.state AS review_state,c.asset_id,c.note FROM jobs j LEFT JOIN candidates c ON c.job_id=j.id WHERE "+where+" ORDER BY j.id DESC,c.id DESC LIMIT ?",(*terms,limit))]
    def review(self,candidate,action,*,note="",confirmed=False):
        if action not in {"approve","reject","revise","duplicate"}:raise ValueError("Unknown review action")
        note=field(note,500,True)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT c.*,j.query,j.style,j.provider FROM candidates c JOIN jobs j ON j.id=c.job_id WHERE c.id=?",(candidate,)).fetchone()
            if not row or row["state"]!="pending":raise ValueError("Candidate not pending")
            asset=None
            if action=="approve":
                if confirmed is not True or not row["vector_hash"]:raise ValueError("Review identity and rights, and attach a valid vector before approval")
                data=read(self.get_blob(row["vector_hash"]),MAX_ASSET)
                accept_svg(data,purpose="asset")
                asset,_=self.library.add(data,row["query"],category="Reviewed generated artwork",tags=row["style"],
                    provenance=f"User-reported {row['provider']}; local vault job {row['job_id']}; raw SHA256 {row['raw_hash']}",
                    license="Review required: generated artwork; verify rights and journal policy")
                self.library.get(asset)
            state={"approve":"approved","reject":"rejected","revise":"revise","duplicate":"duplicate"}[action]
            c.execute("UPDATE candidates SET state=?,asset_id=?,note=? WHERE id=?",(state,asset,note,candidate))
            states={r[0] for r in c.execute("SELECT state FROM candidates WHERE job_id=?",(row["job_id"],))}
            jobstate="approved" if "approved" in states else "generated" if "pending" in states else "revise" if "revise" in states else "rejected"
            c.execute("UPDATE jobs SET state=? WHERE id=?",(jobstate,row["job_id"]))
            self.event(c,row["job_id"],"review "+state)
            return {"candidate":candidate,"state":state,"asset_id":asset,"publication_ready":False}
