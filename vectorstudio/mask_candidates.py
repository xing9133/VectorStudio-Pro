"""Read-only polygon lasso review using isolated SVG alpha coverage.

Coverage is not a semantic segmentation score. Full paths are selected, never
cut or altered. Hidden/occluded geometry may contribute to isolated coverage.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET
import math
import numpy as np
from PIL import Image,ImageDraw
from .svg_document import tag,render,xml
from .region_candidates import bounds
from .gradient_rebuild import shape

MAX_CANVAS=8_000_000
MAX_RENDER_WORK=48_000_000
MAX_FALLBACK_CANVAS=2_000_000

def mask_candidates(doc,points):
    points=list(points)
    if not 3<=len(points)<=128:raise ValueError("Use 3–128 polygon vertices")
    canvas=doc.preview().size
    W,H=canvas
    if W*H>MAX_CANVAS or doc.viewbox!=(0.,0.,float(W),float(H)):
        raise ValueError("Polygon review requires a 1:1 canvas up to 8 megapixels")
    if any(doc.root.get(k) is not None for k in ("transform","style","stroke","stroke-width","filter","mask","clip-path","opacity","display","visibility")):
        raise ValueError("Unsupported root presentation")
    if any(len(p)!=2 or not all(math.isfinite(v) for v in p) or not 0<=p[0]<=W or not 0<=p[1]<=H for p in points):
        raise ValueError("Invalid polygon vertex")
    points=[(float(x),float(y)) for x,y in points]
    mask=Image.new("L",canvas)
    ImageDraw.Draw(mask).polygon(points,fill=255)
    inside=np.asarray(mask)>0
    if inside.sum()<16:raise ValueError("Polygon too small")
    xs,ys=zip(*points);x,y,X,Y=min(xs),min(ys),max(xs),max(ys)
    checked=[];skipped=0
    skipped_large=0;render_work=0;cropped_count=0;full_count=0
    for node in doc.root:
        key=node.get("id")
        if key not in doc.nodes:continue
        if doc.is_locked(key) or node.get("data-vs-object-set"):
            skipped+=1;continue
        box=bounds(node)
        if box is None:skipped+=1;continue
        a,b,A,B=box
        if a>X+1 or A<x-1 or b>Y+1 or B<y-1:continue
        checked.append((node,box))
    if len(checked)>180:raise ValueError("Too many intersecting paths; use a tighter region")
    rows=[]
    # Keep definitions and inherited root properties; use the native renderer.
    # Only eligible flat shapes can enter this loop.
    defs=[n for n in doc.root if tag(n)=="defs"]
    for node,box in checked:
        # For plain opaque polygons/rectangles, the geometry has absolute
        # coordinates and no viewport-relative paint; crop at integer pixel
        # boundaries to the complete shape, NOT merely the lasso rectangle.
        # Other supported geometry retains the old full-canvas evaluation.
        crop=None
        try:
            p,_=shape(node)
            a,b,A,B=p.bounds
            if all(math.isfinite(v) for v in (a,b,A,B)):
                candidate=(max(0,math.floor(a)-2),max(0,math.floor(b)-2),
                           min(W,math.ceil(A)+2),min(H,math.ceil(B)+2))
                if candidate[0]<candidate[2] and candidate[1]<candidate[3]:
                    crop=candidate
        except (TypeError,ValueError,RuntimeError):pass
        attrs=dict(doc.root.attrib)
        if crop is not None:
            a,b,A,B=crop
            attrs.update(width=str(A-a),height=str(B-b),viewBox=f"{a} {b} {A-a} {B-b}")
            selected_mask=inside[b:B,a:A]
            pixels=(A-a)*(B-b);cropped_count+=1
        else:
            if W*H>MAX_FALLBACK_CANVAS:
                skipped_large+=1;continue
            selected_mask=inside;pixels=W*H;full_count+=1
        render_work+=pixels
        if render_work>MAX_RENDER_WORK:raise ValueError("Render work exceeds 48MP; select a tighter region")
        isolated=ET.Element(doc.root.tag,attrs)
        # Flat crop mode needs no defs and avoids changing relative gradient units.
        if crop is None:
            for d in defs:isolated.append(deepcopy(d))
        isolated.append(deepcopy(node))
        alpha=np.asarray(render(isolated).getchannel("A"))
        if alpha.shape!=selected_mask.shape:raise ValueError("Isolated render canvas mismatch")
        total=int(alpha.sum(dtype=np.uint64));over=int(alpha[selected_mask].sum(dtype=np.uint64))
        if not total or not over:continue
        rows.append({"id":node.get("id"),"kind":tag(node),"fill":node.get("fill",""),
                     "coverage":over/total,"whole":over==total,"near":over!=total and over/total>=.8,
                     "outside_alpha_sum":total-over})
    rows.sort(key=lambda r:(-r["coverage"],r["id"]))
    return {"rows":rows,"whole":[r["id"] for r in rows if r["whole"]],
            "near":[r["id"] for r in rows if r["near"]],"checked":len(checked),
            "skipped":skipped,"skipped_large_canvas":skipped_large,"cropped_renders":cropped_count,
            "full_renders":full_count,"rendered_pixels":render_work,"human_review_required":True}
