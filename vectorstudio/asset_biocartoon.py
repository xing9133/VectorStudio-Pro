"""Read-only public BioCartoon catalog and opt-in native SVG retrieval.

Catalog rows, downloadable SVGs and accepted local vectors are separate counts.
No upstream code, PNG-to-vector substitution, or user data upload.
"""
import argparse,gzip,hashlib,json,os,re,sqlite3,tempfile,time
from pathlib import Path
from contextlib import closing
from urllib.parse import quote,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from collections import Counter
from .asset_library import Library
from .asset_svg import MAX_ASSET
from .asset_store import filehash,write_atomic
HOST="assets.biocartoon.com"
URL="https://"+HOST+"/catalog/assets.sqlite.gz"
MAX_DB=256*1024*1024
MAX_COMPRESSED=96*1024*1024
FIELDS=("id","source","source_name","title","category","tags","license","credit","author","source_url","svg_key","png_key")

class RestrictedRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        p=urlsplit(newurl)
        if p.scheme!="https" or p.netloc!=HOST:raise ValueError("Unexpected redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url,limit):
    p=urlsplit(url)
    if p.scheme!="https" or p.netloc!=HOST:raise ValueError("Unexpected asset host")
    req=Request(url,headers={"User-Agent":"VectorStudio-Pro/3.3"})
    deadline=time.monotonic()+120
    with build_opener(RestrictedRedirect()).open(req,timeout=30) as response:
        chunks=[];total=0
        while True:
            data=response.read(min(1024*1024,limit-total+1))
            if not data:break
            total+=len(data)
            if total>limit or time.monotonic()>deadline:raise ValueError("Download limit exceeded")
            chunks.append(data)
    return b"".join(chunks)

def open_catalog(path):
    path=Path(path).resolve(strict=True)
    if not 0<path.stat().st_size<=MAX_DB:raise ValueError("Catalog exceeds limit")
    conn=sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)
    conn.row_factory=sqlite3.Row
    try:
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA query_only=ON")
        kind=conn.execute("SELECT type,sql FROM sqlite_master WHERE name='assets'").fetchone()
        if not kind or kind["type"]!="table" or not re.match(r"(?i)^CREATE TABLE\b",kind["sql"] or ""):raise ValueError("Expected ordinary assets table")
        cols={r["name"] for r in conn.execute("PRAGMA table_info(assets)")}
        if not set(FIELDS)<=cols:raise ValueError("Unsupported public catalog columns")
        return conn
    except Exception:
        conn.close();raise

def refresh(library,*,consent=False):
    if not consent:raise ValueError("Explicit download consent required")
    import io
    compressed=fetch(URL,MAX_COMPRESSED)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as z:data=z.read(MAX_DB+1)
    if len(data)>MAX_DB or not data.startswith(b"SQLite format 3\x00"):raise ValueError("Invalid catalog")
    folder=library.root/"catalogs";folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)/"assets.sqlite";stage.write_bytes(data)
        summary=counts(stage)
        os.replace(stage,folder/"biocartoon.sqlite")
    summary["sha256"]=filehash(folder/"biocartoon.sqlite")
    write_atomic(folder/"biocartoon-report.json",json.dumps(summary,ensure_ascii=False,indent=2).encode())
    return summary

def counts(path):
    with closing(open_catalog(path)) as c:
        result=[dict(r) for r in c.execute("SELECT source,count(*) AS records,sum(CASE WHEN svg_key IS NOT NULL AND svg_key<>'' THEN 1 ELSE 0 END) AS svg_candidates FROM assets GROUP BY source ORDER BY source")]
    return {"sources":result,"records":sum(r["records"] for r in result),"svg_candidates":sum(r["svg_candidates"] for r in result)}

def search(path,query="",source="",limit=50,offset=0,*,svg_only=False):
    if not isinstance(query,str) or len(query)>200 or not 1<=limit<=200 or not 0<=offset<=100000:raise ValueError("Invalid catalog search")
    conditions=["1"];params=[]
    if source:conditions.append("source=?");params.append(source)
    if svg_only:conditions.append("svg_key IS NOT NULL AND svg_key<>''")
    from .asset_synonyms import predicate
    clause,terms=predicate(query,"lower(coalesce(title,'')||' '||coalesce(category,'')||' '||coalesce(tags,''))")
    conditions.append(clause);params.extend(terms)
    with closing(open_catalog(path)) as c:
        return [dict(r) for r in c.execute("SELECT "+",".join(FIELDS)+" FROM assets WHERE "+" AND ".join(conditions)+" ORDER BY id LIMIT ? OFFSET ?",(*params,limit,offset))]

def exact_candidates(path,query,*,limit=200,source_limit=48):
    """Search exact titles across the full catalog, not one keyword page.
    Keep aliases conservative; distribute the bounded result across sources.
    """
    from .asset_synonyms import groups,norm
    if not isinstance(query,str) or not query.strip() or len(query)>200 or not 1<=limit<=200 or not 1<=source_limit<=100:raise ValueError("Invalid exact search")
    concepts=groups(query)
    titles=sorted({norm(query),*(concepts[0] if len(concepts)==1 else ())})
    with closing(open_catalog(path)) as c:
        clause="lower(trim(title)) IN ("+",".join("?" for _ in titles)+") AND svg_key IS NOT NULL AND svg_key<>''"
        sources=[r[0] for r in c.execute("SELECT DISTINCT source FROM assets WHERE "+clause+" ORDER BY source",titles)]
        groups_by_source={}
        for source in sources[:64]:
            groups_by_source[source]=[dict(r) for r in c.execute("SELECT "+",".join(FIELDS)+" FROM assets WHERE "+clause+" AND source=? ORDER BY id LIMIT ?",(*titles,source,source_limit))]
    priority={"bioicons":0,"bioart":1,"reactome":2,"togotv":3}
    order=sorted(groups_by_source,key=lambda s:(priority.get(s,9),str(s)))
    out=[]
    while len(out)<limit and any(groups_by_source.values()):
        for s in order:
            if groups_by_source[s] and len(out)<limit:out.append(groups_by_source[s].pop(0))
    return out

def clean(value,limit,default="Unregistered"):
    return "".join(c for c in str(value or default) if ord(c)>=32)[:limit].replace("url(","url (")
def cached_svg(library,key):
    folder=library.root/"downloads"/"biocartoon-svg"
    token=hashlib.sha256(key.encode("utf-8")).hexdigest()
    dest=folder/(token+".svg")
    if dest.is_file():
        with dest.open("rb") as f:raw=f.read(MAX_ASSET+1)
        if 0<len(raw)<=MAX_ASSET:return raw
    url="https://"+HOST+"/"+quote(key,safe="/")
    raw=fetch(url,MAX_ASSET)
    if not raw:raise ValueError("Empty SVG download")
    write_atomic(dest,raw)
    return raw

def preview_png(path,library,asset_id,*,consent=False):
    """Opt-in catalog preview; never insert a raster as an editable vector."""
    import io
    from PIL import Image
    if not consent:raise ValueError("Explicit preview consent required")
    with closing(open_catalog(path)) as c:
        row=c.execute("SELECT png_key FROM assets WHERE id=?",(asset_id,)).fetchone()
    key=row["png_key"] if row else None
    if not isinstance(key,str) or len(key)>1000 or "\\" in key or any(p in ("",".","..") for p in key.split("/")) or not key.lower().endswith(".png"):
        raise ValueError("No supported catalog preview")
    token=hashlib.sha256(key.encode("utf-8")).hexdigest()
    dest=library.root/"thumb"/"catalog"/(token+".png")
    if dest.is_file():
        with Image.open(dest) as im:
            if im.width<=256 and im.height<=256:return im.convert("RGBA")
    raw=fetch("https://"+HOST+"/"+quote(key,safe="/"),8*1024*1024)
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!="PNG" or im.width*im.height>16_000_000:raise ValueError("Unsupported or oversized preview")
        im=im.convert("RGBA");im.thumbnail((256,256))
        buffer=io.BytesIO();im.save(buffer,format="PNG");write_atomic(dest,buffer.getvalue())
        return im

def import_asset(path,library,asset_id,*,consent=False):
    if not consent:raise ValueError("Explicit download consent required")
    with closing(open_catalog(path)) as c:
        row=c.execute("SELECT "+",".join(FIELDS)+" FROM assets WHERE id=?",(asset_id,)).fetchone()
    if row is None:raise ValueError("Unknown catalog asset")
    key=row["svg_key"]
    if not isinstance(key,str) or len(key)>1000 or "\\" in key or any(p in ("",".","..") for p in key.split("/")) or not key.lower().endswith(".svg"):
        raise ValueError("No supported native SVG; catalog entry retained")
    url="https://"+HOST+"/"+quote(key,safe="/")
    raw=cached_svg(library,key)
    label=clean(row["license"],150)
    provenance="BioCartoon / "+clean(row["source_name"] or row["source"],80)+" / "+clean(row["credit"] or row["author"],170)+" / "+clean(row["source_url"] or url,200)
    return library.add(raw,clean(row["title"],200),clean(row["category"],100),clean(row["tags"],400,""),provenance[:512],"Review required: "+label)

def import_batch(path,library,ids,*,consent=False):
    if not consent:raise ValueError("Explicit download consent required")
    ids=list(dict.fromkeys(ids))
    if not 1<=len(ids)<=200:raise ValueError("Select 1–200 catalog entries")
    report={"scanned":0,"added":0,"duplicates":0,"rejected":0,"errors":[],"truncated":False,"imported":[]}
    for key in ids:
        report["scanned"]+=1
        try:
            asset,new=import_asset(path,library,key,consent=True)
            report["added" if new else "duplicates"]+=1
            report["imported"].append({"catalog_id":key,"local_id":asset})
        except Exception as exc:
            report["rejected"]+=1
            if len(report["errors"])<40:report["errors"].append({"name":key,"reason":str(exc)[:160]})
    write_atomic(library.root/"catalogs"/"biocartoon-last-batch.json",json.dumps(report,ensure_ascii=False,indent=2).encode())
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=Path,required=True)
    p.add_argument("--refresh",action="store_true")
    p.add_argument("--source",default="")
    p.add_argument("--sample",type=int,default=0)
    a=p.parse_args(argv)
    if not 0<=a.sample<=200:p.error("sample must be 0–200")
    lib=Library(a.library);path=lib.root/"catalogs"/"biocartoon.sqlite"
    summary=refresh(lib,consent=True) if a.refresh else counts(path)
    if a.sample:
        report={"scanned":0,"added":0,"duplicates":0,"rejected":0,"errors":[],"sources":{}}
        for row in search(path,source=a.source,limit=a.sample,svg_only=True):
            report["scanned"]+=1
            source=report["sources"].setdefault(row["source"],{"added":0,"duplicates":0,"rejected":0})
            try:
                _,new=import_asset(path,lib,row["id"],consent=True);status="added" if new else "duplicates"
            except Exception as exc:
                status="rejected";report["errors"].append({"id":row["id"],"reason":str(exc)[:160]})
            report[status]+=1;source[status]+=1
        summary["sample"]=report
    write_atomic(lib.root/"catalogs"/"biocartoon-acceptance.json",json.dumps(summary,ensure_ascii=False,indent=2).encode())
    print(json.dumps(summary,ensure_ascii=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
