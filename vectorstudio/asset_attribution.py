"""Portable, reviewable asset attribution snapshots, not a license verifier."""
import json,os,re,tempfile
from pathlib import Path
from .svg_document import tag,DEFS

KEY="data-vs-attribution"
HASH=re.compile(r"[0-9a-f]{64}\Z")

def validated(rows):
    if not isinstance(rows,list) or len(rows)>32:raise ValueError("Invalid source record count")
    result=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"provenance","license"}:raise ValueError("Invalid source record")
        if any(not isinstance(v,str) or not 1<=len(v)<=512 or any(ord(c)<32 for c in v) or re.search(r"(?i)url\s*\(",v) for v in row.values()):
            raise ValueError("Invalid source text")
        if row not in result:result.append(dict(row))
    return result

def attach(group,sources):
    if sources is None:return
    rows=validated(sources)
    if rows:group.set(KEY,json.dumps(rows,ensure_ascii=False,separators=(",",":")))

def collect(document,library=None):
    found={}
    def visit(node,hidden=False):
        if tag(node) in DEFS:return
        # Deliberately conservative: include all potentially visible instances,
        # even if covered by another object. Do not claim exact visible usage.
        hidden=hidden or node.get("display")=="none"
        if hidden:return
        asset=node.get("data-vs-asset")
        if asset and HASH.fullmatch(asset):
            raw=node.get(KEY);rows=[]
            if raw:
                try:
                    if len(raw.encode("utf-8"))>65536:raise ValueError("Oversized metadata")
                    rows=validated(json.loads(raw))
                except (ValueError,TypeError):rows=[]
            if not rows and library is not None:
                try:rows=validated(library.sources(asset))
                except (ValueError,OSError):rows=[]
            item=found.setdefault(asset,{"sha256":asset,"instances":0,"sources":[],"unresolved_instances":0})
            item["instances"]+=1
            if not rows:item["unresolved_instances"]+=1
            for row in rows:
                if row not in item["sources"]:item["sources"].append(row)
        for child in node:visit(child)
    visit(document.root)
    return list(found.values())

def report(document,library=None):
    items=collect(document,library)
    lines=["VectorStudio Pro — 素材来源与许可核对清单","",
           "此清单依据对象保存的来源记录；不是法律授权证明，也不是科学内容审核。",
           "素材可能经过修改。请核实原作者、适用许可证、原始链接及期刊要求。",
           "排除 display=none 的隐藏对象及定义；被遮挡或透明对象仍可能计入。",
           "普通导入/复刻路径没有可追踪素材 ID，不能由此证明原图授权完整。","",
           f"可追踪素材：{len(items)} 种；实例：{sum(i['instances'] for i in items)} 个。",""]
    for i,item in enumerate(items,1):
        lines.append(f"{i}. SHA256 {item['sha256']} · {item['instances']} 个实例")
        if item["unresolved_instances"]:lines.append(f"   {item['unresolved_instances']} 个实例来源待人工核实")
        for row in item["sources"]:
            lines.append("   "+row["provenance"])
            lines.append("   许可记录："+row["license"])
        lines.append("")
    if not items:lines.append("没有可追踪的素材实例。请人工记录原图和其他来源。")
    return "\n".join(lines)+"\n"

def export_report(path,document,library=None):
    p=Path(path).absolute()
    if p.suffix.lower()!=".txt" or p.exists() or p.is_symlink():raise ValueError("Choose a new TXT report path")
    data=report(document,library).encode("utf-8")
    if len(data)>4*1024*1024:raise ValueError("Attribution report exceeds limit")
    with tempfile.TemporaryDirectory(dir=p.parent,prefix=".vs-attribution-") as tmp:
        staged=Path(tmp)/"attribution.txt";staged.write_bytes(data);os.link(staged,p)
    return p
