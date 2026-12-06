"""Opt-in pinned Bioicons download, bounded archive import and local license records."""
import argparse,hashlib,json,os,re,stat,tempfile,time
from collections import Counter
from pathlib import Path
from urllib.parse import quote,urlsplit
from urllib.request import Request,urlopen
from zipfile import ZipFile
from .asset_library import Library
from .asset_svg import MAX_ASSET

PIN="30f1dd71314bf99d22668318769e5f91834660ee"
REPO="https://github.com/duerrsimon/bioicons"
URL="https://codeload.github.com/duerrsimon/bioicons/zip/"+PIN
ROOT="bioicons-"+PIN+"/static/icons/"
MAX_ARCHIVE=384*1024*1024
MAX_EXPANDED=800*1024*1024
LICENSES={"cc-0":"CC0 1.0","cc-by-3.0":"CC BY 3.0","cc-by-4.0":"CC BY 4.0"}
CORE={"Blood_Immunology":"免疫 血液","Cell_culture":"细胞培养","Cell_membrane":"细胞膜","Cell_types":"细胞类型",
      "Intracellular_components":"细胞器 胞内结构","Lab_apparatus":"实验仪器","Nucleic_acids":"核酸",
      "Receptors_channels":"受体 离子通道","Genetics":"遗传学","Extracellular_matrix":"细胞外基质",
      "Neuroscience":"神经科学","Oncology":"肿瘤"}
ALIASES={"mitochondri":"线粒体","mitochondrium":"线粒体","macrophage":"巨噬细胞","microglia":"小胶质细胞",
         "lysosome":"溶酶体","nucleus":"细胞核","neuron":"神经元","syringe":"注射器","golgi":"高尔基体",
         "endoplasmic":"内质网","lipid":"脂质","cholesterol":"胆固醇","ribosome":"核糖体"}
def filehash(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def read_member(z,info,limit):
    if info.file_size>limit or info.flag_bits&1 or stat.S_ISLNK(info.external_attr>>16):
        raise ValueError("Oversized, encrypted or linked archive entry")
    with z.open(info) as f:data=f.read(limit+1)
    if len(data)>limit:raise ValueError("Archive entry exceeds limit")
    return data

def write_atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent,prefix=".vs-pack-") as tmp:
        staged=Path(tmp)/"item";staged.write_bytes(data);os.replace(staged,path)

def import_archive(path,library,*,core=True,include_unreviewed=False):
    path=Path(path)
    if not 0<path.stat().st_size<=MAX_ARCHIVE:raise ValueError("Archive exceeds 384 MiB")
    digest=filehash(path)
    stats={"source":"Bioicons","pin":PIN,"archive_sha256":digest,"archive_bytes":path.stat().st_size,
           "scanned":0,"added":0,"duplicates":0,"rejected":0,"errors":[],"truncated":False,
           "excluded_license":0,"excluded_category":0,"categories":{},"review_required":0,"review_required_accepted":0}
    accepted=Counter();reasons=Counter()
    with ZipFile(path) as z:
        infos=z.infolist()
        if len(infos)>20000 or len({x.filename for x in infos})!=len(infos) or sum(x.file_size for x in infos)>MAX_EXPANDED:
            raise ValueError("Invalid/oversized source archive")
        licenses={}
        codes=set(LICENSES)
        if include_unreviewed:
            codes.update(i.filename[len(ROOT):].split("/")[0] for i in infos if i.filename.startswith(ROOT) and "/" in i.filename[len(ROOT):] and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}",i.filename[len(ROOT):].split("/")[0]))
        for code in sorted(codes):
            try:info=z.getinfo(ROOT+code+"/LICENSE")
            except KeyError:continue
            data=read_member(z,info,256*1024)
            if not data.strip():raise ValueError("Empty license file")
            licenses[code]=data
        if not licenses and not include_unreviewed:raise ValueError("Missing pinned Bioicons license files")
        for code,data in licenses.items():write_atomic(library.root/"licenses"/PIN/(code+".txt"),data)
        for info in infos:
            if not info.filename.startswith(ROOT) or not info.filename.lower().endswith(".svg"):continue
            parts=info.filename[len(ROOT):].split("/")
            if len(parts)!=4 or any(not s or s in {".",".."} or "\\" in s or any(ord(c)<32 for c in s) for s in parts):
                continue
            code,category,author,filename=parts
            pending=code not in LICENSES or code not in licenses
            if pending and not include_unreviewed:stats["excluded_license"]+=1;continue
            if core and category not in CORE:stats["excluded_category"]+=1;continue
            stats["scanned"]+=1
            stats["review_required"]+=int(pending)
            try:
                data=read_member(z,info,MAX_ASSET)
                name=Path(filename).stem.replace("_"," ").replace("-"," ")
                tags=CORE.get(category,category.replace("_"," "))+" "+name
                tags+=" "+" ".join(chinese for term,chinese in ALIASES.items() if term in name.casefold())
                source=REPO+"/blob/"+PIN+"/static/icons/"+"/".join(quote(s,safe="") for s in parts)
                provenance=f"Bioicons / {author} / {source}"
                label=LICENSES[code] if not pending else "Review required: "+code[:150]+(" (license file missing)" if code not in licenses else "")
                _,new=library.add(data,name[:200],CORE.get(category,category.replace("_"," "))[:100],tags[:400],provenance,label)
                stats["review_required_accepted"]+=int(pending)
                stats["added" if new else "duplicates"]+=1;accepted[category]+=1
            except Exception as exc:
                stats["rejected"]+=1
                reasons[str(exc).splitlines()[0][:100]]+=1
                if len(stats["errors"])<40:stats["errors"].append({"name":"/".join(parts)[:200],"reason":str(exc)[:160]})
    if filehash(path)!=digest:raise ValueError("Archive changed during import")
    stats["categories"]=dict(accepted)
    stats["rejection_reasons"]=dict(reasons.most_common())
    write_atomic(library.root/"packs"/("bioicons-"+PIN+("-core" if core else "-all")+("-inclusive" if include_unreviewed else "")+".json"),
                 json.dumps(stats,ensure_ascii=False,indent=2).encode("utf-8"))
    return stats

def download(library,*,consent=False,core=True,include_unreviewed=False):
    if not consent:raise ValueError("Explicit download consent required")
    cache=library.root/"downloads";cache.mkdir(exist_ok=True)
    target=cache/("bioicons-"+PIN+".zip")
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=cache,prefix=".vs-download-") as tmp:
            staged=Path(tmp)/"download.zip";size=0;deadline=time.monotonic()+300
            req=Request(URL,headers={"User-Agent":"VectorStudio-Pro-AssetHub/3.1","Accept":"application/zip"})
            with urlopen(req,timeout=45) as response,staged.open("wb") as out:
                parsed=urlsplit(response.geturl())
                if parsed.scheme!="https" or parsed.hostname!="codeload.github.com":raise ValueError("Unexpected download destination")
                header=response.headers.get("Content-Length")
                if header and int(header)>MAX_ARCHIVE:raise ValueError("Bioicons download too large")
                while True:
                    if time.monotonic()>deadline:raise RuntimeError("Bioicons download timed out")
                    chunk=response.read(1024*1024)
                    if not chunk:break
                    size+=len(chunk)
                    if size>MAX_ARCHIVE:raise ValueError("Bioicons download too large")
                    out.write(chunk)
            # Verify ZIP header before putting it into the permanent cache.
            with ZipFile(staged) as z:
                if not any(i.filename.startswith(ROOT) for i in z.infolist()):raise ValueError("Unexpected source archive")
            os.replace(staged,target)
    return import_archive(target,library,core=core,include_unreviewed=include_unreviewed)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=Path,required=True)
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive",type=Path)
    source.add_argument("--download",action="store_true")
    p.add_argument("--all-permissive",action="store_true")
    p.add_argument("--all-candidates",action="store_true",help="All categories; retain nonstandard or missing licenses as review-required")
    args=p.parse_args(argv);lib=Library(args.library)
    opts=dict(core=not (args.all_permissive or args.all_candidates),include_unreviewed=args.all_candidates)
    r=download(lib,consent=True,**opts) if args.download else import_archive(args.archive,lib,**opts)
    print(json.dumps(r,ensure_ascii=True));return 0 if r["added"]+r["duplicates"] else 1

if __name__=="__main__":raise SystemExit(main())
