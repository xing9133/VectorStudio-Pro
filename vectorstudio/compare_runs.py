"""Compare actual local SVG outputs against one diagram; never call providers."""
import argparse
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time
from xml.etree import ElementTree as ET
from .engine import read_diagram
from .cell_engine import safe_svg
from .fusion import sha,render_svg,full_resolution_metrics
from ._free_svg.validate_vector_svg import audit_svg


def compare(source,candidates,pending=()):
    source=Path(source).resolve(strict=True)
    candidates=list(candidates);pending=list(pending)
    names=[name for name,_ in candidates]+pending
    if not candidates or len(names)>32 or len(set(names))!=len(names) or any(not isinstance(n,str) or not 1<=len(n)<=100 or any(ord(c)<32 for c in n) for n in names):
        raise ValueError("Use 1–32 uniquely named candidates, including pending entries")
    digest=sha(source);ref=read_diagram(source)
    if sha(source)!=digest:raise ValueError("Source changed during import")
    rows=[]
    for name,filename in candidates:
        row={"candidate":name,"status":"rejected"};start=time.monotonic()
        try:
            path=Path(filename).resolve(strict=True)
            if path.suffix.lower()!=".svg":raise ValueError("Candidate must be SVG")
            safe_svg(path);before=sha(path)
            audit=audit_svg(path,strict_ids=True,allow_raster=False)
            if audit["status"]!="PASS" or audit["view_box"]!=[0,0,*ref.size]:raise ValueError("Strict SVG/canvas audit failed")
            root=ET.parse(path).getroot()
            for key,expected in zip(("width","height"),ref.size):
                raw=root.get(key)
                if raw is not None and (not re.fullmatch(r"\d+(?:\.\d+)?(?:px)?",raw) or abs(float(raw.removesuffix("px"))-expected)>1e-6):
                    raise ValueError("Candidate viewport differs")
            rendered=render_svg(path);facts=full_resolution_metrics(ref,rendered)
            if sha(path)!=before or before!=audit["sha256"]:raise ValueError("Candidate changed during evaluation")
            row.update(facts,status="measured",svg_sha256=before,svg_bytes=path.stat().st_size,
                       vector_elements=audit["vector_element_count"],live_text_nodes=audit["counts"].get("text",0),
                       raster_nodes=audit["raster_node_count"],path_commands=sum(len(re.findall(r"[MmZzLlHhVvCcSsQqTtAa]",n.get("d",""))) for n in root.iter() if n.tag.rsplit("}",1)[-1]=="path"))
        except (OSError,RuntimeError,ValueError,ET.ParseError) as exc:
            row["reason"]=str(exc).splitlines()[0][:180]
        row["evaluation_seconds"]=round(time.monotonic()-start,3);rows.append(row)
    if sha(source)!=digest:raise ValueError("Source changed during evaluation")
    rows.extend({"candidate":name,"status":"not_measured"} for name in pending)
    return {"schema":"vectorstudio-comparison/1","source_sha256":digest,"source_size":list(ref.size),
            "metric":"native-size white-composited RGB SSIM (7x7), MAE 0–255",
            "scientific_correctness_verified":False,"semantic_editability_verified":False,
            "conversion_time_and_cost_measured":False,"rows":rows}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--input-kind",choices=["diagram"],required=True)
    p.add_argument("--candidate",nargs=2,action="append",default=[],metavar=("NAME","SVG"))
    p.add_argument("--pending",action="append",default=[])
    args=p.parse_args(argv)
    if args.output.suffix.lower()!=".json" or args.output.exists() or args.output.is_symlink():raise ValueError("Choose a new JSON report")
    report=compare(args.source,args.candidate,args.pending)
    with TemporaryDirectory(prefix=".vs-compare-",dir=args.output.parent) as tmp:
        file=Path(tmp)/"report.json";file.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        os.link(file,args.output)
    print(json.dumps(report,ensure_ascii=True))
    return 0 if any(r["status"]=="measured" for r in report["rows"]) else 1

if __name__=="__main__":raise SystemExit(main())
