"""Manually reviewed scientific connectors as ordinary editable SVG geometry.

This module creates explicit user-selected symbols. It neither recognizes nor
infers activation, inhibition, molecular identity, or causal relationships.
"""
import math,re
from .svg_document import NS,tag

KINDS=("arrow","filled_arrow","inhibition","line")
def attributes(start,end,kind="arrow",color="#333333",width=2.,head=10.):
    if kind not in KINDS:raise ValueError("Unknown connector kind")
    if not isinstance(color,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",color):
        raise ValueError("Color must be #RRGGBB")
    if len(start)!=2 or len(end)!=2 or not all(math.isfinite(v) and abs(v)<=32000 for v in (*start,*end,width,head)):
        raise ValueError("Invalid connector geometry")
    x,y=start;X,Y=end
    length=math.hypot(X-x,Y-y)
    if not .25<=width<=40 or not 3<=head<=100 or length<max(2.,width*2,head if kind!="line" else 0):
        raise ValueError("Connector length, stroke or head size is invalid")
    u,v=(X-x)/length,(Y-y)/length
    def pt(a,b):return f"{a:.10g} {b:.10g}"
    d=f"M {pt(x,y)} L {pt(X,Y)}"
    if kind=="arrow":
        a,b=X-head*u,Y-head*v
        d+=f" M {pt(a-head*.45*v,b+head*.45*u)} L {pt(X,Y)} L {pt(a+head*.45*v,b-head*.45*u)}"
    elif kind=="filled_arrow":
        a,b=X-head*u,Y-head*v
        h=max(width*.75,head*.45);s=width/2
        vertices=[(x-s*v,y+s*u),(a-s*v,b+s*u),(a-h*v,b+h*u),(X,Y),
                  (a+h*v,b-h*u),(a+s*v,b-s*u),(x+s*v,y-s*u)]
        d="M "+" L ".join(pt(p,q) for p,q in vertices)+" Z"
    elif kind=="inhibition":
        d+=f" M {pt(X-head*.5*v,Y+head*.5*u)} L {pt(X+head*.5*v,Y-head*.5*u)}"
    return {"d":d,"fill":color if kind=="filled_arrow" else "none","stroke":"none" if kind=="filled_arrow" else color,"stroke-width":format(width,".10g"),
            "stroke-linecap":"round","stroke-linejoin":"round",
            "data-vs-connector":kind,"data-vs-start":pt(x,y),"data-vs-end":pt(X,Y),
            "data-vs-head":format(head,".10g")}

def describe(node):
    if tag(node)!="path" or node.get("data-vs-connector") not in KINDS:
        raise ValueError("Select a native VectorStudio connector")
    if node.get("style") or len(node):
        raise ValueError("Styled or nested connector is unsupported")
    try:
        start=tuple(map(float,node.get("data-vs-start","").split()))
        end=tuple(map(float,node.get("data-vs-end","").split()))
        kind=node.get("data-vs-connector");color=node.get("fill" if kind=="filled_arrow" else "stroke","")
        width=float(node.get("stroke-width","2"));head=float(node.get("data-vs-head","10"))
        expected=attributes(start,end,kind,color,width,head)
    except (TypeError,ValueError) as exc:raise ValueError("Invalid connector metadata") from exc
    # Anchor tools can change d directly. Never regenerate a customized path
    # from stale metadata: preserve those edits as ordinary vector geometry.
    if any(node.get(k)!=expected[k] for k in ("d","fill","stroke","stroke-linecap","stroke-linejoin")):
        raise ValueError("Connector geometry was customized; use ordinary path editing")
    return {"start":start,"end":end,"kind":kind,"color":color,"width":width,"head":head}
