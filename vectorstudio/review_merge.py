"""Combine source-bound OCR suggestions without replacing reviewed geometry."""
import math
from copy import deepcopy

SCHEMA="vectorstudio-ocr-review/1"

def bounds(row,W,H):
    p=row.get("ocr_polygon")
    if not isinstance(p,list) or len(p)!=4 or any(not isinstance(a,list) or len(a)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in a) for a in p):
        raise ValueError("Invalid candidate polygon")
    xs,ys=zip(*p);box=(min(xs),min(ys),max(xs),max(ys))
    x,y,X,Y=box
    if not(0<=x<X<=W and 0<=y<Y<=H) or min(X-x,Y-y)<2:raise ValueError("Candidate outside source")
    return box

def valid_text(text):
    return isinstance(text,str) and bool(text.strip()) and len(text)<=512 and not any(ord(c)<32 for c in text)

def overlap(a,b):
    x,y,X,Y=a;u,v,U,V=b
    i=max(0,min(X,U)-max(x,u))*max(0,min(Y,V)-max(y,v))
    aa=(X-x)*(Y-y);bb=(U-u)*(V-v)
    return i/(aa+bb-i),i/min(aa,bb),min(aa,bb)/max(aa,bb)

def merge_reviews(base,incoming,identity,provider):
    if not isinstance(provider,str) or not 1<=len(provider)<=80 or any(ord(c)<32 for c in provider):raise ValueError("Invalid provider label")
    W,H=(identity["source_canvas"][k] for k in ("width","height"))
    def validate(doc):
        if not isinstance(doc,dict) or doc.get("review_schema")!=SCHEMA or any(doc.get(k)!=v for k,v in identity.items()):
            raise ValueError("Candidate manifest belongs to a different source")
        rows=doc.get("text_elements")
        if not isinstance(rows,list) or len(rows)>4000:raise ValueError("Invalid candidate list")
        for row in rows:
            if not isinstance(row,dict) or not valid_text(row.get("content")) or type(row.get("approved")) is not bool:
                raise ValueError("Invalid candidate text or approval")
            bounds(row,W,H)
        return rows
    incoming_rows=validate(incoming)
    result=deepcopy(base) if base is not None else {"schema_version":"1.0","review_schema":SCHEMA,**deepcopy(identity),"text_elements":[]}
    rows=validate(result)
    ids=[r.get("id") for r in rows]
    if len(set(ids))!=len(ids) or any(not isinstance(k,str) or not k.startswith("ocr-") or not k[4:].isdigit() for k in ids):raise ValueError("Invalid existing IDs")
    used=set(ids);boxes=[bounds(r,W,H) for r in rows]
    stats={"matched":0,"alternatives":0,"added":0,"ambiguous":0,"human_review_required":True}
    serial=1
    for item in incoming_rows:
        text=item["content"];b=bounds(item,W,H)
        matches=[];conflicts=[]
        for i,a in enumerate(boxes):
            iou,containment,ratio=overlap(a,b)
            if iou>=.55 and ratio>=.65:matches.append(i)
            elif containment>=.35:conflicts.append(i)
        if len(matches)>1 or conflicts:
            # Do not insert a broad proposal which could erase two labels,
            # an adjacent arrow or an already reviewed neighboring text.
            stats["ambiguous"]+=1
            continue
        if matches:
            row=rows[matches[0]];stats["matched"]+=1
            if text!=row["content"]:
                alt=row.setdefault("alternatives",[])
                if text not in alt and len(alt)<10:alt.append(text);stats["alternatives"]+=1
            sources=row.setdefault("suggestion_sources",[])
            if provider not in sources and len(sources)<16:sources.append(provider)
            continue
        if len(rows)>=4000:raise ValueError("Merged list exceeds limit")
        while f"ocr-{serial:03d}" in used:serial+=1
        key=f"ocr-{serial:03d}";used.add(key)
        # Refit geometry from real original ink. Never trust a provider's
        # approval, coordinates beyond the validated box, or style metadata.
        x,y,X,Y=b
        rows.append({"id":key,"content":text,"ocr_polygon":[[x,y],[X,y],[X,Y],[x,Y]],
                     "approved":False,"manual":True,"ocr_confidence":0.0,
                     "suggestion_sources":[provider]})
        boxes.append(b);stats["added"]+=1
    stats["approved_preserved"]=sum(r["approved"] for r in rows)
    return result,stats
