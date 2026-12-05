"""Read-only candidate selection for reviewed regions.

Only flat, untransformed geometry is considered. Bounds are conservative
control-point hulls, not segmentation masks. Cross-boundary objects are
reported but never automatically selected or edited.
"""
import math
from .path_nodes import parse_path,coordinates
from .svg_document import tag

def bounds(node):
    kind=tag(node)
    if any(node.get(k) is not None for k in ("transform","style","clip-path","mask","filter","marker-start","marker-mid","marker-end","display","visibility","vector-effect")):
        return None
    if len(node):return None
    def num(k,default="0"):
        x=float(node.get(k,default))
        if not math.isfinite(x) or abs(x)>32000:raise ValueError("Invalid geometry")
        return x
    try:
        if kind=="path":
            pts=[(x,y) for _,_,x,y,_ in coordinates(parse_path(node.get("d","")))]
        elif kind=="line":
            pts=[(num("x1"),num("y1")),(num("x2"),num("y2"))]
        elif kind=="rect":
            x,y,w,h=[num(k) for k in ("x","y","width","height")]
            if min(w,h)<=0:return None
            pts=[(x,y),(x+w,y+h)]
        elif kind in ("ellipse","circle"):
            x,y=num("cx"),num("cy")
            rx=num("r") if kind=="circle" else num("rx")
            ry=rx if kind=="circle" else num("ry")
            if min(rx,ry)<=0:return None
            pts=[(x-rx,y-ry),(x+rx,y+ry)]
        else:return None
        if not pts or len(pts)>150000:return None
        xs,ys=zip(*pts)
        # Conservative SVG miter extension; line caps can extend beyond endpoints.
        pad=0 if node.get("stroke","none")=="none" else num("stroke-width","1")*max(1,num("stroke-miterlimit","4"))
        if pad<0:return None
        return (min(xs)-pad,min(ys)-pad,max(xs)+pad,max(ys)+pad)
    except (ValueError,TypeError,OverflowError):return None

def candidates(doc,region):
    if len(region)!=4 or not all(math.isfinite(v) for v in region):raise ValueError("Invalid region")
    x,y,X,Y=region
    vx,vy,vw,vh=doc.viewbox
    if not(vx<=x<X<=vx+vw and vy<=y<Y<=vy+vh):raise ValueError("Region outside canvas")
    if any(doc.root.get(k) is not None for k in ("transform","style","stroke","stroke-width","filter","mask","clip-path")):
        raise ValueError("Unsupported root presentation")
    result={"contained":[],"crossing":[],"skipped":0,"human_review_required":True}
    for node in doc.root:
        key=node.get("id")
        if key not in doc.nodes:continue
        if doc.is_locked(key) or node.get("data-vs-object-set"):
            result["skipped"]+=1;continue
        box=bounds(node)
        if box is None:result["skipped"]+=1;continue
        a,b,A,B=box
        if a>=x and b>=y and A<=X and B<=Y:result["contained"].append(key)
        elif a<=X and A>=x and b<=Y and B>=y:result["crossing"].append(key)
    return result
