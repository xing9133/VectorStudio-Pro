"""V3.5.33 reference benchmark: actual files, native-size metrics, local regions.

Reuse compare_runs. Never generate or upload a private reference automatically.
Direct original drawing (different composition) is not a fidelity candidate.
"""
import argparse,json,re,hashlib
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image,ImageDraw
from .compare_runs import compare
from .fusion import render_svg,full_resolution_metrics,heatmap,sha
from .engine import read_diagram,trace_diagram
from .svg_document import SVGDocument,tag,white

def region_list(raw,size):
    if not isinstance(raw,list) or len(raw)>24:raise ValueError("At most 24 reviewed regions")
    names=set();out=[]
    for item in raw:
        if not isinstance(item,dict) or set(item)!={"name","box"}:raise ValueError("Expected name and pixel box")
        name=item["name"];b=item["box"]
        if not isinstance(name,str) or not name.strip() or len(name)>80 or name in names:raise ValueError("Unique region names required")
        if not isinstance(b,list) or len(b)!=4 or any(type(v) is not int for v in b):raise ValueError("Integer pixel box required")
        x,y,X,Y=b
        if not(0<=x<X<=size[0] and 0<=y<Y<=size[1] and X-x>=16 and Y-y>=16):raise ValueError("Invalid region extent")
        names.add(name);out.append(item)
    return out

def inspect_editability(path,expected_labels):
    doc=SVGDocument(path);before=doc.preview()
    labels=[(k,"".join(n.itertext()).strip()) for k,n in doc.nodes.items() if tag(n)=="text"]
    counts={}
    for k,label in labels:counts[label]=counts.get(label,0)+1
    required={}
    for label in expected_labels:required[label]=counts.get(label,0)
    groups=[k for k,n in doc.nodes.items() if tag(n)=="g"]
    # Explicit editor roundtrip. No claim about logical grouping from IDs.
    return {"native_text_count":len(labels),"exact_expected_live_label_matches":required,
            "expected_label_list_supplied":bool(expected_labels),"editable_group_count":len(groups),
            "semantic_groups_verified":False,"arrow_meaning_verified":False,
            "manual_edit_review_required":True,"rendered_size":list(before.size)}

def run(source,folder,*,candidates=(),pending=(),regions=(),expected_labels=(),offline=False,credit="",cell_runtime=None,text_mask=None):
    source=Path(source);folder=Path(folder);ref=read_diagram(source);digest=sha(source)
    if not isinstance(credit,str) or len(credit)>4000:raise ValueError("Credit text too large")
    regions=region_list(list(regions),ref.size)
    include=None
    if text_mask is not None:
        from .graphic_metrics import validate_mask
        include=validate_mask(text_mask,digest,ref.size)
    labels=list(expected_labels)
    if len(labels)>200 or any(not isinstance(s,str) or not s.strip() or len(s)>200 for s in labels) or len(set(labels))!=len(labels):raise ValueError("Invalid reviewed label list")
    candidates=list(candidates);pending=list(pending)
    names=[name for name,_ in candidates]+pending+(["offline-style","offline-fidelity"] if offline else [])+(["cell-precision","cell-precision-64","cell-contour"] if cell_runtime is not None else [])
    if not names or len(names)>16 or len(set(names))!=len(names):raise ValueError("Use distinct candidate names")
    if folder.exists() or folder.is_symlink() or not folder.parent.is_dir():raise ValueError("Choose new report folder")
    folder.mkdir()
    ref.save(folder/"reference.png")
    attempts=[]
    if offline:
        for mode in ("style","fidelity"):
            name="offline-"+mode;path=folder/(name+".svg")
            try:
                trace_diagram(source,path,quality=mode);candidates.append((name,path))
            except (ValueError,RuntimeError,OSError) as e:
                attempts.append({"candidate":name,"status":"generation_failed","reason":str(e)[:250]})
    if cell_runtime is not None:
        from .cell_engine import trace_cell
        for name in ("cell-precision","cell-precision-64","cell-contour"):
            path=folder/(name+".svg")
            try:
                trace_cell(source,path,runtime=cell_runtime,engine=name);candidates.append((name,path))
            except (ValueError,RuntimeError,OSError) as e:
                attempts.append({"candidate":name,"status":"generation_failed","reason":str(e)[:250]})
    if sha(source)!=digest:raise ValueError("Source changed")
    if candidates:
        report=compare(source,candidates,pending)
    else:
        report={"source_sha256":digest,"source_size":list(ref.size),"rows":[{"candidate":n,"status":"not_measured"} for n in pending]}
    report["rows"].extend(attempts)
    report.update({"schema":"vectorstudio-reference-acceptance/1","source_credit":credit,"regions":regions,
                   "scientific_correctness_verified":False,"semantic_editability_verified":False,
                   "publication_ready":False,"live_model_calls":0,
                   "global_ssim_challenge_target":0.97,
                   "note":"Similarity applies only to faithful reconstruction of the same reference, not independently designed figures."})
    if include is not None:report["reviewed_text_mask"]=text_mask
    paths=dict(candidates);panels=[("Reference",ref)]
    for i,row in enumerate(report["rows"]):
        if row["status"]!="measured":continue
        path=paths[row["candidate"]]
        if sha(path)!=row["svg_sha256"]:raise ValueError("Candidate changed after comparison")
        im=render_svg(path)
        if sha(path)!=row["svg_sha256"]:raise ValueError("Candidate changed during rendering")
        row["region_metrics"]=[{"name":r["name"],"box":r["box"],**full_resolution_metrics(ref.crop(r["box"]),im.crop(r["box"]))} for r in regions]
        row["global_target_met"]=row["full_resolution_rgb_ssim"]>=.97
        if include is not None:
            from .graphic_metrics import measure
            row["graphics_only_metrics"]=measure(ref,im,include)
        try:row["editor"]=inspect_editability(path,labels)
        except (ValueError,RuntimeError,OSError) as e:row["editor"]={"status":"rejected","reason":str(e)[:250]}
        if sha(path)!=row["svg_sha256"]:raise ValueError("Candidate changed during editor check")
        im.save(folder/f"candidate-{i+1}.png");diff=heatmap(ref,im);diff.save(folder/f"difference-{i+1}.png")
        panels.extend([(f"{row['candidate']} | SSIM {row['full_resolution_rgb_ssim']:.5f}",im),(f"{row['candidate']} | difference",diff)])
    if sha(source)!=digest:raise ValueError("Reference changed during benchmark")
    sheet=Image.new("RGB",(1000,350*((len(panels)+1)//2)),"white");draw=ImageDraw.Draw(sheet)
    for i,(label,im) in enumerate(panels):
        x=(i%2)*500;y=(i//2)*350
        p=white(im.convert("RGBA"));p.thumbnail((480,310))
        sheet.paste(p,(x+(500-p.width)//2,y+28))
        draw.text((x+10,y+5),label.encode("ascii","replace").decode(),fill="black")
    sheet.save(folder/"comparison.png")
    (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("--output",type=Path,required=True);p.add_argument("--input-kind",choices=["diagram"],required=True)
    p.add_argument("--candidate",nargs=2,action="append",default=[]);p.add_argument("--pending",action="append",default=[])
    p.add_argument("--cell-checkout",type=Path);p.add_argument("--cell-python",type=Path)
    p.add_argument("--offline",action="store_true");p.add_argument("--regions",type=Path);p.add_argument("--labels",type=Path);p.add_argument("--credit",default="")
    p.add_argument("--text-mask",type=Path,help="Reviewed source-bound text exclusion manifest")
    a=p.parse_args(argv)
    def load(p):return json.loads(p.read_text(encoding="utf-8")) if p else []
    runtime=None
    if bool(a.cell_checkout)!=bool(a.cell_python):raise ValueError("Provide both prepared Cell runtime paths")
    if a.cell_checkout:
        from .cell_engine import LocalCellRuntime
        runtime=LocalCellRuntime(a.cell_checkout,a.cell_python)
    r=run(a.source,a.output,candidates=a.candidate,pending=a.pending,regions=load(a.regions),expected_labels=load(a.labels),offline=a.offline,credit=a.credit,cell_runtime=runtime,text_mask=load(a.text_mask) if a.text_mask else None)
    print(json.dumps(r,ensure_ascii=True));return 0 if any(x["status"]=="measured" for x in r["rows"]) else 1
if __name__=="__main__":raise SystemExit(main())
