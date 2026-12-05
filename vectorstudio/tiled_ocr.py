"""Overlapping local OCR tiles. Detection only; never approve or erase text.

Use the pinned Free-Svg runtime, lift polygons back to the original PNG
coordinate space, discard candidates cut by internal tile edges, and deduplicate
overlapping boxes without trusting recognition as scientific truth.
"""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from . import ocr

def starts(length,tile,overlap):
    if length<=tile:return [0]
    step=tile-overlap
    out=list(range(0,length-tile+1,step))
    if out[-1]!=length-tile:out.append(length-tile)
    return out

def box(row):
    xs,ys=zip(*row["ocr_polygon"])
    return min(xs),min(ys),max(xs),max(ys)

def duplicate(a,b):
    x,y,X,Y=box(a);u,v,U,V=box(b)
    inter=max(0,min(X,U)-max(x,u))*max(0,min(Y,V)-max(y,v))
    aa=(X-x)*(Y-y);bb=(U-u)*(V-v)
    if min(aa,bb)<=0:return False
    # Require similar size as well as overlap: do not suppress a short label
    # merely because a different OCR pass combined it with a neighboring label.
    return inter/(aa+bb-inter)>=.65 and min(aa,bb)/max(aa,bb)>=.7

def lift(row,rect,canvas):
    x,y,X,Y=rect;W,H=canvas
    if not isinstance(row,dict):return None
    content=row.get("content");poly=row.get("ocr_polygon")
    if not isinstance(content,str) or not content.strip() or len(content)>512 or any(ord(c)<32 for c in content):return None
    if not isinstance(poly,list) or len(poly)!=4 or any(not isinstance(p,list) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in p) for p in poly):return None
    xs,ys=zip(*poly);l,t,r,b=min(xs),min(ys),max(xs),max(ys)
    if not(0<=l<r<=X-x and 0<=t<b<=Y-y) or min(r-l,b-t)<2:return None
    if (x>0 and l<5) or (y>0 and t<5) or (X<W and X-x-r<5) or (Y<H and Y-y-b<5):return None
    confidence=row.get("ocr_confidence",0)
    if type(confidence) not in (int,float) or not math.isfinite(confidence):confidence=0
    confidence=max(0.,min(1.,float(confidence)))
    # Crop-derived baseline/size/font metadata must not be reused at full size.
    # The established manual-label path refits geometry against the original.
    return {"content":content,"ocr_polygon":[[a+x,b+y] for a,b in poly],
            "ocr_confidence":confidence,"manual":True,"approved":False}

def detect_tiled(source,output,runtime,*,tile=1024,overlap=192):
    source,output=Path(source),Path(output)
    if output.suffix.lower()!=".json" or output.exists() or output.is_symlink():raise ValueError("Choose a new review JSON")
    if type(tile) is not int or type(overlap) is not int or not 512<=tile<=1536 or not 96<=overlap<=tile//3:raise ValueError("Invalid tile/overlap settings")
    identity=ocr._identity(source)
    with Image.open(source) as img:original=img.convert("RGBA")
    W,H=original.size
    rects=[(x,y,min(x+tile,W),min(y+tile,H)) for y in starts(H,tile,overlap) for x in starts(W,tile,overlap)]
    if len(rects)>36:raise ValueError("More than 36 tiles; use larger tiles or crop the diagram")
    rows=[];rejected=0
    with TemporaryDirectory(prefix=".vs-tiled-ocr-",dir=output.parent) as tmp:
        work=Path(tmp)
        for i,rect in enumerate(rects):
            folder=work/str(i);folder.mkdir()
            crop=folder/"crop.png";original.crop(rect).save(crop)
            runtime.prepare(crop,folder)
            manifest=ocr._json(folder/"text-manifest.json")
            if any(manifest.get(k)!=v for k,v in ocr._identity(crop).items()):raise ValueError("Tile manifest identity mismatch")
            candidates=manifest.get("text_elements")
            if not isinstance(candidates,list) or len(candidates)>4000:raise ValueError("Invalid tile OCR rows")
            for row in candidates:
                candidate=lift(row,rect,(W,H))
                if candidate is None:rejected+=1;continue
                rows.append(candidate)
            if len(rows)>12000:raise ValueError("Too many tile candidates")
        # Highest confidence representative; preserve conflicting text as an
        # unapproved alternative for the reviewer, not an extra removal box.
        kept=[];duplicates=0
        for row in sorted(rows,key=lambda r:-r["ocr_confidence"]):
            existing=next((r for r in kept if duplicate(r,row)),None)
            if existing is not None:
                duplicates+=1
                if row["content"]!=existing["content"]:
                    alternatives=existing.setdefault("alternatives",[])
                    if row["content"] not in alternatives and len(alternatives)<5:alternatives.append(row["content"])
            else:kept.append(row)
            if len(kept)>4000:raise ValueError("Too many review labels")
        kept.sort(key=lambda r:(box(r)[1],box(r)[0]))
        for i,row in enumerate(kept,1):row["id"]=f"ocr-{i:03d}"
        if ocr._identity(source)!=identity:raise ValueError("Source changed during OCR")
        doc={"schema_version":"1.0","review_schema":ocr.SCHEMA,**identity,"text_elements":kept}
        temp=work/"review.json";ocr._write_json(temp,doc)
        if temp.stat().st_size>ocr.MAX_MANIFEST:raise ValueError("Review exceeds manifest size limit")
        ocr._publish(temp,output)
    return {"output":str(output),"candidates":len(kept),"approved":0,"tiles":len(rects),"duplicates":duplicates,"rejected":rejected}
