"""Manual label separation for a flat opaque Cell-style traced SVG.

This is a conservative reviewed-rectangle tool, not automatic OCR, text
segmentation or semantic organelle grouping. It never rewrites the input.
"""
import argparse,json,math,re
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np
import pathops
from .svg_document import SVGDocument,NS,tag,xml,render
from .spatial_paths import polygons
from .polygon_cut import path_data
from .fusion import sha
S="{"+NS+"}"
COLOR=re.compile(r"#[0-9a-fA-F]{6}")
COMMON={"id","fill","stroke","stroke-width","fill-opacity","stroke-opacity","fill-rule","opacity","data-name","data-structure-kind"}
def intersects(a,b):return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
def contains(a,b):return a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]
def rectangle(b):
    x,y,X,Y=b;p=pathops.Path();p.moveTo(x,y);p.lineTo(X,y);p.lineTo(X,Y);p.lineTo(x,Y);p.close();return p
def bounds(n):
    if tag(n)=="line":
        x,y,X,Y=[float(n.get(k,"0")) for k in ("x1","y1","x2","y2")]
        w=float(n.get("stroke-width","1"))/2
        return min(x,X)-w,min(y,Y)-w,max(x,X)+w,max(y,Y)+w
    x,y,w,h=[float(n.get(k,"0")) for k in ("x","y","width","height")]
    return x,y,x+w,y+h
def validate(rows,W,H):
    if not isinstance(rows,list) or not 1<=len(rows)<=200:raise ValueError("Use 1–200 reviewed label rectangles")
    seen=set();boxes=[];area=0
    for r in rows:
        if not isinstance(r,dict) or set(r)!={"id","box","background","text","x","y","size","fill","weight"}:raise ValueError("Invalid label row")
        k=r["id"];b=r["box"]
        if not isinstance(k,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}",k) or k in seen:raise ValueError("Unique label IDs required")
        if not isinstance(b,list) or len(b)!=4 or any(type(x) is not int for x in b):raise ValueError("Integer label box required")
        x,y,X,Y=b
        if not(0<=x<X<=W and 0<=y<Y<=H) or any(intersects(b,z) for z in boxes):raise ValueError("Invalid or overlapping label box")
        if not isinstance(r["text"],str) or len(r["text"])>200 or any(ord(c)<32 for c in r["text"]):raise ValueError("Plain single-line text required")
        if any(not isinstance(r[k],str) or not COLOR.fullmatch(r[k]) for k in ("background","fill")):raise ValueError("Use solid hex colors")
        if r["weight"] not in ("normal","bold"):raise ValueError("Invalid font weight")
        if any(type(r[k]) not in (int,float) or not math.isfinite(r[k]) for k in ("x","y","size")) or not(x<=r["x"]<=X and y<=r["y"]<=Y and 4<=r["size"]<=160):raise ValueError("Invalid label placement")
        seen.add(k);boxes.append(b);area+=(X-x)*(Y-y)
    if area>W*H*.35:raise ValueError("Review excessive label area")
    return deepcopy(rows)

def plan(doc,rows,*,family="Arial"):
    before=doc.preview();W,H=before.size
    if tuple(doc.viewbox)!=(0,0,W,H):raise ValueError("Require exact pixel-aligned canvas")
    if not isinstance(family,str) or not re.fullmatch(r"[\w ,'-]{1,100}",family):raise ValueError("Invalid font family")
    rows=validate(rows,W,H);source=doc.root
    if set(source.attrib)-{"viewBox","width","height","version","id","preserveAspectRatio"}:raise ValueError("Unsupported canvas presentation")
    for n in source:
        kind=tag(n);allowed=COMMON|({"d"} if kind=="path" else {"x","y","width","height"} if kind=="rect" else {"x1","y1","x2","y2"} if kind=="line" else set())
        if kind not in ("path","rect","line") or len(n) or set(n.attrib)-allowed or any(n.get(k,"1") not in ("1","1.0") for k in ("opacity","fill-opacity","stroke-opacity")):raise ValueError("Only flat opaque trace geometry supported")
        if kind in ("path","rect") and (n.get("stroke","none")!="none" or not COLOR.fullmatch(n.get("fill",""))):raise ValueError("Only flat solid fills supported")
        if kind=="line" and not COLOR.fullmatch(n.get("stroke","")):raise ValueError("Unsupported line paint")
        if n.get("fill-rule","nonzero") not in ("nonzero","evenodd"):raise ValueError("Invalid fill rule")
    accepted=[];rejected=[]
    for r in rows:
        cross=[n.get("id") for n in source if tag(n)=="line" and intersects(bounds(n),r["box"]) and not contains(r["box"],bounds(n))]
        if cross:rejected.append({"id":r["id"],"reason":"crossing native line","objects":cross[:8]})
        else:accepted.append(r)
    if not accepted:raise ValueError("No safe rectangles")
    boxes=[r["box"] for r in accepted];mask=pathops.Path()
    for b in boxes:mask.addPath(rectangle(b))
    occupied={n.get("id") for n in source.iter()}
    def unique(k):
        base=k;i=0
        while k in occupied:i+=1;k=f"{base}-{i}"
        occupied.add(k);return k
    root=ET.Element(source.tag,dict(source.attrib));graphics=ET.SubElement(root,S+"g",{"id":unique("vs-graphics-layer"),"data-name":"Graphics"})
    changed=removed=0
    for n in source:
        kind=tag(n)
        if kind=="path":
            parts=polygons(n.get("d",""))
            if not parts:raise ValueError("Unsupported polygon path")
            if not any(intersects(b,z) for _,b in parts for z in boxes):graphics.append(deepcopy(n));continue
            p=pathops.Path();p.fillType=pathops.FillType.EVEN_ODD if n.get("fill-rule")=="evenodd" else pathops.FillType.WINDING
            for data,_ in parts:
                tokens=data.split();pts=[(float(tokens[i+1]),float(tokens[i+2])) for i in range(0,len(tokens)-1,3)]
                p.moveTo(*pts[0])
                for v in pts[1:]:p.lineTo(*v)
                p.close()
        else:
            b=bounds(n)
            if not any(intersects(b,z) for z in boxes):graphics.append(deepcopy(n));continue
            if any(contains(z,b) for z in boxes):removed+=1;continue
            if kind=="line":raise ValueError("Unexpected line crossing")
            p=rectangle(b)
        result=pathops.op(p,mask,pathops.PathOp.DIFFERENCE);d,count=path_data(result)
        if not count:removed+=1;continue
        attrs={k:v for k,v in n.attrib.items() if k not in ("x","y","width","height","d","fill-rule")}
        attrs.update(d=d,**{"fill-rule":"evenodd" if result.fillType==pathops.FillType.EVEN_ODD else "nonzero"})
        graphics.append(ET.Element(S+"path",attrs));changed+=1
    for r in accepted:
        x,y,X,Y=r["box"];ET.SubElement(graphics,S+"rect",{"id":unique("vs-cleared-"+r["id"]),"x":str(x),"y":str(y),"width":str(X-x),"height":str(Y-y),"fill":r["background"]})
    clean=deepcopy(root);layer=ET.SubElement(root,S+"g",{"id":unique("vs-editable-labels"),"data-name":"Editable labels"})
    for r in accepted:
        if not r["text"]:continue
        n=ET.SubElement(layer,S+"text",{"id":unique("vs-text-"+r["id"]),"x":str(r["x"]),"y":str(r["y"]),"font-size":str(r["size"]),"font-family":family,"font-weight":r["weight"],"fill":r["fill"]});n.text=r["text"]
    after=render(root);blank=render(clean)
    if after.size!=before.size or blank.size!=before.size:raise ValueError("Canvas changed")
    outside=np.ones((H,W),bool)
    for x,y,X,Y in boxes:outside[y:Y,x:X]=False
    a=np.asarray(before);delta=np.any(a!=np.asarray(after),axis=2);delta_blank=np.any(a!=np.asarray(blank),axis=2)
    report={"accepted_ids":[r["id"] for r in accepted],"rejected":rejected,"live_text_count":len(layer),
        "paths_modified":changed,"objects_removed":removed,"outside_label_pixels_changed":int((delta&outside).sum()),
        "outside_blank_pixels_changed":int((delta_blank&outside).sum()),"strict_outside_exact":not bool((delta&outside).any() or (delta_blank&outside).any()),
        "manual_review_required":True,"publication_ready":False,"semantic_grouping_verified":False}
    return clean,root,report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("manifest",type=Path);p.add_argument("--output",type=Path,required=True);p.add_argument("--font",default="Arial")
    a=p.parse_args(argv)
    if a.output.exists() or a.output.is_symlink() or not a.output.parent.is_dir():raise ValueError("Choose new output directory")
    if a.manifest.stat().st_size>256*1024:raise ValueError("Manifest too large")
    m=json.loads(a.manifest.read_text(encoding="utf-8"))
    if not isinstance(m,dict) or set(m)!={"source_sha256","labels"} or m["source_sha256"]!=sha(a.source):raise ValueError("Manifest must match exact input SVG")
    doc=SVGDocument(a.source);clean,root,report=plan(doc,m["labels"],family=a.font)
    if sha(a.source)!=m["source_sha256"]:raise ValueError("Source changed")
    a.output.mkdir()
    for name,tree in (("graphics-only",clean),("editable-layered",root)):
        f=a.output/(name+".svg");f.write_bytes(xml(tree));SVGDocument(f).preview().save(a.output/(name+".png"))
    (a.output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))
    return 0
if __name__=="__main__":raise SystemExit(main())
