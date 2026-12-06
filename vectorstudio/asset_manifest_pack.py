"""Local manifest-based asset packs, independent of any upstream application.

A manifest records claimed provenance, never establishes legal permission.
Unknown and nonstandard licenses are retained as review-required records.
No network access, extraction, or automatic license clearance.
"""
import argparse,json,re,stat
from collections import Counter
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit
from zipfile import ZipFile
from .asset_store import MAX_ARCHIVE,MAX_EXPANDED,read_member,filehash,write_atomic
from .asset_svg import MAX_ASSET
from .asset_library import Library

LICENSES={"CC0-1.0":"CC0 1.0","CC-BY-3.0":"CC BY 3.0","CC-BY-4.0":"CC BY 4.0"}
MAX_ITEMS=10000
MAX_MANIFEST=8*1024*1024
SLUG=re.compile(r"[a-z0-9][a-z0-9._-]{0,79}\Z")
def field(value,limit=200):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or any(ord(c)<32 for c in value):raise ValueError("Invalid manifest text")
    return value
def member_name(value):
    value=field(value,512)
    if "\\" in value or ":" in value or any(p in ("",".","..") for p in value.split("/")) or not value.lower().endswith(".svg"):
        raise ValueError("Invalid SVG member path")
    return value
def source_url(value):
    value=field(value,320)
    p=urlsplit(value)
    if p.scheme!="https" or not p.hostname or p.username or p.password or any(c.isspace() for c in value):
        raise ValueError("Expected HTTPS source link")
    return value
def license_label(value,reviewed=False):
    declared=field(value,200) if value else "Unregistered"
    if re.search(r"(?i)url\s*\(",declared):raise ValueError("Invalid license text")
    return LICENSES[declared] if reviewed and declared in LICENSES else "Review required: "+declared

def parse_manifest(raw,*,reviewed=False):
    obj=json.loads(raw.decode("utf-8"))
    if not isinstance(obj,dict) or set(obj)!={"schema","pack","version","assets"} or type(obj["schema"]) is not int or obj["schema"]!=1:
        raise ValueError("Unsupported pack manifest schema")
    pack,version=obj["pack"],obj["version"]
    if not all(isinstance(v,str) and SLUG.fullmatch(v) and v not in {".",".."} for v in (pack,version)):raise ValueError("Invalid pack identifier")
    if not isinstance(obj["assets"],list) or not 1<=len(obj["assets"])<=MAX_ITEMS:raise ValueError("Invalid asset count")
    rows=[];paths=set()
    for row in obj["assets"]:
        if not isinstance(row,dict) or "path" not in row or set(row)-{"path","name","category","tags","author","source","license"}:
            raise ValueError("Invalid manifest asset fields")
        path=member_name(row["path"])
        if path in paths:raise ValueError("Duplicate manifest path")
        paths.add(path)
        name=field(row.get("name") or PurePosixPath(path).stem[:200]);category=field(row.get("category") or "待分类",100);author=field(row.get("author") or "Unregistered author",100)
        tags=row.get("tags") or []
        if not isinstance(tags,list) or len(tags)>30:raise ValueError("Invalid asset tags")
        keywords=" ".join(field(t,80) for t in tags)
        url=source_url(row["source"]) if row.get("source") else "Unregistered source: "+path[:250]
        provenance=f"{pack} / {author} / {url}"
        if len(provenance)>512 or len(keywords)>512 or re.search(r"(?i)url\s*\(",provenance):
            raise ValueError("Oversized or unsupported provenance")
        rows.append((path,name,category,keywords,provenance,license_label(row.get("license"),reviewed and bool(row.get("source") and row.get("author")))))
    return pack,version,rows

def import_manifest_pack(path,library,*,reviewed=False):
    path=Path(path)
    if not 0<path.stat().st_size<=MAX_ARCHIVE:raise ValueError("Archive exceeds size limit")
    checksum=filehash(path)
    with ZipFile(path) as z:
        infos=z.infolist()
        if len(infos)>20000 or len({i.filename for i in infos})!=len(infos) or sum(i.file_size for i in infos)>MAX_EXPANDED:
            raise ValueError("Invalid or oversized archive")
        if "manifest.json" in z.namelist():
            pack,version,rows=parse_manifest(read_member(z,z.getinfo("manifest.json"),MAX_MANIFEST),reviewed=reviewed)
        else:
            pack,version,rows="unregistered","v1",[]
        declared={row[0] for row in rows}
        # Also discover undeclared SVGs; no license is inferred from filename.
        for info in infos:
            if not info.filename.lower().endswith(".svg") or info.filename in declared:continue
            try:member=member_name(info.filename)
            except ValueError:continue
            p=PurePosixPath(member)
            rows.append((member,p.stem[:200],p.parent.name[:100] or "待分类",p.stem[:200],f"{pack} / Unregistered source: {member[:300]}","Review required: Unregistered"))
        if not rows or len(rows)>MAX_ITEMS:raise ValueError("Invalid asset count")
        # Preflight all declared file references before modifying the library.
        for row in rows:
            info=z.getinfo(row[0])
            if info.file_size>MAX_ASSET or info.flag_bits&1 or stat.S_ISLNK(info.external_attr>>16):
                raise ValueError("Invalid declared asset member")
        report={"source":pack,"version":version,"archive_sha256":checksum,"scanned":0,"added":0,"duplicates":0,"rejected":0,"errors":[],"truncated":False,"review_required":0,"review_required_accepted":0}
        counts=Counter();categories=Counter()
        for member,name,category,tags,provenance,license in rows:
            report["scanned"]+=1
            pending=license.startswith("Review required:")
            report["review_required"]+=int(pending)
            try:
                data=read_member(z,z.getinfo(member),MAX_ASSET)
                _,new=library.add(data,name,category,tags,provenance,license)
                report["added" if new else "duplicates"]+=1
                categories[category]+=1
                report["review_required_accepted"]+=int(pending)
            except Exception as exc:
                report["rejected"]+=1
                counts[str(exc).splitlines()[0][:160]]+=1
                if len(report["errors"])<40:report["errors"].append({"name":member[:200],"reason":str(exc)[:160]})
    if filehash(path)!=checksum:raise ValueError("Archive changed during import; review partial import")
    report["categories"]=dict(categories)
    report["rejection_reasons"]=dict(counts)
    report["license_review"]="Declared license retained; review-required entries are not publication-cleared"
    write_atomic(library.root/"packs"/f"{pack}-{version}-{checksum}.json",json.dumps(report,ensure_ascii=False,indent=2).encode("utf-8"))
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=Path,required=True)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--reviewed",action="store_true",help="Attest reviewed supported license records; unknown records remain pending")
    a=p.parse_args(argv)
    r=import_manifest_pack(a.archive,Library(a.library),reviewed=a.reviewed)
    print(json.dumps(r,ensure_ascii=True))
    return 0 if r["added"]+r["duplicates"] else 1

if __name__=="__main__":raise SystemExit(main())
