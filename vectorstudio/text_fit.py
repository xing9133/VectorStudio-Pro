"""Optional local font/size/baseline fitting for already reviewed plain labels.

No transcription correction, no font downloads, no path conversion. Candidate
search uses Pillow; the final acceptance gate uses the actual SVG renderer.
"""
from copy import deepcopy
import math
import os
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageColor
from .svg_document import NS,render,white,xml

S="{"+NS+"}"
FAMILIES=("Arial","Liberation Sans","Noto Sans","DejaVu Sans","Roboto Condensed","Liberation Sans Narrow")
MAX_FIT_PIXELS=8_000_000
MAX_FIT_LABELS=100

def fonts(weight="bold"):
    if weight not in {"normal","bold"}:raise ValueError("Invalid font weight")
    found={}
    if os.name=="nt":
        folder=Path(os.environ.get("WINDIR",r"C:\Windows"))/"Fonts"
        choices=(("Arial","arialbd.ttf"),("Calibri","calibrib.ttf"),("Segoe UI","segoeuib.ttf"),("Arial Narrow","arialnb.ttf")) if weight=="bold" else (("Arial","arial.ttf"),("Calibri","calibri.ttf"),("Segoe UI","segoeui.ttf"),("Arial Narrow","arialn.ttf"))
        for family,name in choices:
            path=folder/name
            if path.is_file():found[family]=path
    else:
        for family in FAMILIES:
            try:
                result=subprocess.run(["fc-match","-f","%{family}\n%{file}",family+(":style=Bold" if weight=="bold" else ":style=Regular")],
                                      capture_output=True,text=True,timeout=5,check=True).stdout.splitlines()
                if len(result)==2 and family.casefold() in {s.strip().casefold() for s in result[0].split(",")} and Path(result[1]).is_file():
                    found[family]=Path(result[1])
            except (OSError,subprocess.SubprocessError):continue
    return found

def mae(a,b):
    # Preserve uint8 storage for full canvases; accumulate signed differences
    # in strips rather than allocating several full-size float arrays.
    if a.shape!=b.shape:raise ValueError("Metric shape mismatch")
    if a.dtype==np.uint8 and b.dtype==np.uint8:
        total=0
        for y in range(0,a.shape[0],128):
            total+=int(np.abs(a[y:y+128].astype(np.int16)-b[y:y+128].astype(np.int16)).sum(dtype=np.int64))
        return total/a.size
    return float(np.abs(a.astype(np.float32,copy=False)-b.astype(np.float32,copy=False)).mean())

def fit_label(node,row,reference,base,available,cache):
    if (len(node) or not node.text or len(node.text)>100 or node.get("transform") or node.get("style")
        or node.get("text-anchor","start")!="start" or node.get("font-weight","normal") not in ("normal","400","bold","700")
        or node.get("font-style","normal")!="normal" or node.get("opacity","1") not in ("1","1.0")
        or node.get("fill-opacity","1") not in ("1","1.0") or node.get("stroke","none")!="none"
        or not re.fullmatch(r"#[0-9a-fA-F]{6}",node.get("fill",""))):
        return None
    try:
        x,y,fs=map(float,(node.get("x"),node.get("y"),node.get("font-size")))
        points=row["ocr_polygon"]
        xs,ys=zip(*points)
        if not all(math.isfinite(v) for v in (x,y,fs,*xs,*ys)) or not 5<=fs<=80:return None
        H,W=reference.shape[:2]
        l=max(0,math.floor(min(xs))-4);t=max(0,math.floor(min(ys))-4)
        r=min(W,math.ceil(max(max(xs),x+fs*len(node.text)*.8))+4)
        b=min(H,math.ceil(max(max(ys),y+fs*.3))+4)
    except (ValueError,TypeError,KeyError):return None
    if min(r-l,b-t)<3 or (r-l)*(b-t)>50000:return None
    target=reference[t:b,l:r].astype(np.float32);bg=base[t:b,l:r].astype(np.float32)
    rgb=np.array(ImageColor.getrgb(node.get("fill")),dtype=np.float32)
    best=None;scale=3 if fs<=40 else 2;pad=6
    step=2 if fs<=40 else max(2,round(fs*scale/16))
    for family,path in available.items():
        for size in range(max(6,round(fs*.8*scale)),round(fs*1.5*scale)+1,step):
            key=(family,size)
            try:
                if key not in cache:cache[key]=ImageFont.truetype(str(path),size)
                font=cache[key]
                mask=Image.new("L",((r-l+2*pad)*scale,(b-t+2*pad)*scale))
                ImageDraw.Draw(mask).text(((x-l+pad)*scale,(y-t+pad)*scale),node.text,font=font,anchor="ls",fill=255)
                raster=np.asarray(mask.resize((r-l+2*pad,b-t+2*pad),Image.Resampling.LANCZOS),dtype=np.float32)/255
            except (OSError,ValueError,UnicodeError):continue
            for dx in range(-3,4):
                for dy in range(-4,3):
                    a=raster[pad-dy:pad-dy+b-t,pad-dx:pad-dx+r-l,None]
                    score=mae(bg*(1-a)+rgb*a,target)
                    if best is None or score<best[0]:best=(score,family,size/scale,x+dx,y+dy)
    if best is None:return None
    _,family,size,nx,ny=best
    return {"font-family":family,"font-size":str(round(size,3)),"x":str(round(nx,3)),"y":str(round(ny,3))},(l,t,r,b)

def calibrate(source,svg,rows,available=None):
    """Modify only a temporary work SVG, and only on measured render improvement."""
    by_weight={w:fonts(w) for w in ("normal","bold")} if available is None else {"normal":available,"bold":available}
    if not any(by_weight.values()):return {"applied":False,"reason":"No suitable installed fonts"}
    root=ET.parse(svg).getroot()
    with Image.open(source) as im:original=im.convert("RGBA")
    if original.getextrema()[3]!=(255,255):return {"applied":False,"reason":"Transparent source unsupported"}
    try:box=tuple(map(float,root.get("viewBox","").replace(","," ").split()))
    except ValueError:return {"applied":False,"reason":"Unsupported viewport"}
    if box!=(0.,0.,float(original.width),float(original.height)) or original.width*original.height>MAX_FIT_PIXELS or root.get("transform") or root.get("style"):
        return {"applied":False,"reason":"Unsupported text-fit canvas"}
    before=white(render(root))
    if before.size!=original.size:return {"applied":False,"reason":"Viewport mismatch"}
    reference=np.asarray(original.convert("RGB"))
    baseline=np.asarray(before)
    base_root=deepcopy(root);lookup={r["id"]:r for r in rows}
    eligible=[n for n in root if n.tag==S+"text" and n.get("id") in lookup]
    if len(eligible)>MAX_FIT_LABELS:return {"applied":False,"reason":"More than 100 labels; use ordinary review"}
    for node in list(base_root):
        if node.tag==S+"text" and node.get("id") in lookup:base_root.remove(node)
    base=np.asarray(white(render(base_root)))
    del base_root
    proposals=[];cache={}
    for node in eligible:
        weight="bold" if node.get("font-weight") in {"bold","700"} else "normal"
        result=fit_label(node,lookup[node.get("id")],reference,base,by_weight[weight],cache.setdefault(weight,{}))
        if result is None:continue
        attrs,box=result
        proposals.append((node,dict(node.attrib),box))
        node.attrib.update(attrs)
    candidate=np.asarray(white(render(root)))
    accepted=0
    # Reject individually degraded crops, then recheck the complete result.
    for node,attrs,(l,t,r,b) in proposals:
        if mae(reference[t:b,l:r],candidate[t:b,l:r])>=mae(reference[t:b,l:r],baseline[t:b,l:r]):
            node.attrib.clear();node.attrib.update(attrs)
        else:accepted+=1
    del candidate,base
    final=np.asarray(white(render(root)))
    old,new=mae(reference,baseline),mae(reference,final)
    if not accepted or new>=old-1e-5:return {"applied":False,"reason":"No measured render improvement","before_mae":old,"after_mae":old}
    Path(svg).write_bytes(xml(root))
    return {"applied":True,"fitted_labels":accepted,"before_mae":old,"after_mae":new,
            "fonts":sorted(set().union(*[set(v) for v in by_weight.values()])),"content_changed":False,"human_review_required":True}
