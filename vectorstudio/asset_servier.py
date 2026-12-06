"""Servier official slide-kit adapter. Local download/cache; no artwork redistribution."""
import argparse,json,os,tempfile,time,stat
from pathlib import Path,PurePosixPath
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from zipfile import ZipFile
from collections import Counter
from .asset_store import MAX_ARCHIVE,MAX_EXPANDED,filehash,write_atomic
from .asset_pptx import extract,MAX_ZIP
from .asset_library import Library
URL="https://smart.servier.com/wp-content/uploads/ServierMedicalArt-all-kits.zip"
PAGE="https://smart.servier.com/image-kits-by-category/"
CREDIT="Servier Medical Art (Les Laboratoires Servier) / "+PAGE

def import_kits(path,library,*,official=False):
    path=Path(path)
    if not 0<path.stat().st_size<=MAX_ARCHIVE:raise ValueError("Invalid kit archive size")
    checksum=filehash(path)
    report={"source":"Servier Medical Art","archive_sha256":checksum,"scanned":0,"added":0,"duplicates":0,"rejected":0,"errors":[],"truncated":False,"decks":[]}
    reasons=Counter()
    with ZipFile(path) as z,tempfile.TemporaryDirectory(prefix="vs-servier-") as tmp:
        infos=z.infolist()
        if len(infos)>20000 or len({i.filename for i in infos})!=len(infos) or sum(i.file_size for i in infos)>MAX_EXPANDED:
            raise ValueError("Invalid kit archive")
        decks=[i for i in infos if i.filename.lower().endswith((".pptx",".ppt")) and not i.is_dir() and not i.filename.startswith("__MACOSX/")]
        if not decks or len(decks)>200:raise ValueError("Invalid kit deck count")
        for i,info in enumerate(decks):
            name=PurePosixPath(info.filename).name
            try:
                if info.flag_bits&1 or stat.S_ISLNK(info.external_attr>>16) or info.file_size>MAX_ZIP:
                    raise ValueError("Unsafe deck member")
                if not name.lower().endswith(".pptx"):raise ValueError("Legacy PPT requires separate trusted conversion")
                dest=Path(tmp)/f"deck-{i}.pptx"
                with z.open(info) as src,dest.open("wb") as out:
                    size=0
                    for chunk in iter(lambda:src.read(1024*1024),b""):
                        size+=len(chunk)
                        if size>MAX_ZIP:raise ValueError("Deck exceeds limit")
                        out.write(chunk)
                record=(CREDIT+" / "+name[:120]+(" / official download" if official else " / user-supplied archive"),"CC BY 4.0" if official else "Review required: claimed Servier CC BY 4.0")
                stats=extract(dest,library,source_record=record,category=("Servier · "+PurePosixPath(name).stem)[:100])
                for key in ("scanned","added","duplicates","rejected"):report[key]+=stats[key]
                report["truncated"]|=stats["truncated"]
                report["decks"].append({"name":name,**{k:stats[k] for k in ("scanned","added","duplicates","rejected")}})
                for error in stats["errors"]:
                    reasons[error["reason"]]+=1
                    if len(report["errors"])<40:report["errors"].append(error)
            except Exception as exc:
                report["decks"].append({"name":name,"error":str(exc)[:200]})
                reasons[str(exc)[:160]]+=1
                if len(report["errors"])<40:report["errors"].append({"name":name[:200],"reason":str(exc)[:160]})
    if filehash(path)!=checksum:raise ValueError("Archive changed during import")
    report["sampled_rejection_reasons"]=dict(reasons)
    write_atomic(library.root/"packs"/("servier-"+checksum+".json"),json.dumps(report,ensure_ascii=False,indent=2).encode())
    return report

def download(library,*,consent=False):
    if not consent:raise ValueError("Explicit download consent required")
    cache=library.root/"downloads";cache.mkdir(exist_ok=True)
    target=cache/"servier-official-kits.zip"
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            staged=Path(tmp)/"download.zip";size=0;deadline=time.monotonic()+300
            req=Request(URL,headers={"User-Agent":"VectorStudio-Pro/3.3"})
            with urlopen(req,timeout=45) as response,staged.open("wb") as out:
                p=urlsplit(response.geturl())
                if p.scheme!="https" or p.hostname!="smart.servier.com":raise ValueError("Unexpected download destination")
                for chunk in iter(lambda:response.read(1024*1024),b""):
                    size+=len(chunk)
                    if size>MAX_ARCHIVE or time.monotonic()>deadline:raise ValueError("Download size/time limit")
                    out.write(chunk)
            with ZipFile(staged) as z:
                if not any(i.filename.lower().endswith(".pptx") for i in z.infolist()):raise ValueError("Missing PPTX kits")
            os.replace(staged,target)
    return import_kits(target,library,official=True)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument("--archive",type=Path);mode.add_argument("--download",action="store_true")
    a=p.parse_args(argv);lib=Library(a.library)
    r=download(lib,consent=True) if a.download else import_kits(a.archive,lib)
    print(json.dumps(r,ensure_ascii=True));return 0 if r["added"]+r["duplicates"] else 1
if __name__=="__main__":raise SystemExit(main())
