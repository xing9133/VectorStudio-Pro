"""Explicit object-anchored native connectors for parametric biological components.

Anchors are side midpoints of the isolated rendered component's local bounding
frame, not inferred molecular binding sites. Synchronization occurs inside
the same SVGDocument transaction as the target edit.
"""
import json,math
from functools import lru_cache
from xml.etree import ElementTree as ET
from .svg_document import NS,tag,matrix,multiply,render
from .manual_connector import attributes,describe as connector_info
from .bio_components import describe as component_info,native

START="data-vs-link-start"
END="data-vs-link-end"
START_SIDE="data-vs-link-start-side"
END_SIDE="data-vs-link-end-side"
GAP="data-vs-link-gap"
FIELDS=(START,END,START_SIDE,END_SIDE,GAP)
SIDES=("left","right","top","bottom","center")
MAX_LINKS=64

def is_link(node):return any(k in node.attrib for k in FIELDS)

@lru_cache(maxsize=256)
def local_bounds(kind,encoded):
    params=json.loads(encoded)
    _,group=native(kind,params)
    # The known native component generators are bounded; conservative padding
    # includes curved membranes, line caps and branch tips.
    extent=max(80.,*(float(params.get(k,0)) for k in ("length","width","height","diameter")),abs(float(params.get("curvature",0)))+float(params.get("tail_length",0))+40)
    if kind=="ubiquitin_chain":extent=max(extent,float(params["height"])/2+float(params["mod_count"])*24+20)
    root=ET.Element("{"+NS+"}svg",{"viewBox":f"{-extent} {-extent} {2*extent} {2*extent}","width":"768","height":"768"})
    root.append(group)
    im=render(root)
    box=im.getchannel("A").getbbox()
    if not box or box[0]==0 or box[1]==0 or box[2]==im.width or box[3]==im.height:raise ValueError("Cannot determine component frame")
    return tuple(-extent+v*2*extent/im.width for v in box)

def point(doc,key,side):
    if side not in SIDES or key not in doc.nodes:raise ValueError("Invalid or missing biological anchor")
    node=doc.nodes[key]
    kind,params=component_info(node)
    x,y,X,Y=local_bounds(kind,json.dumps(params,sort_keys=True,separators=(",",":")))
    cx,cy=(x+X)/2,(y+Y)/2
    px,py={"left":(x,cy),"right":(X,cy),"top":(cx,y),"bottom":(cx,Y),"center":(cx,cy)}[side]
    a,b,c,d,e,f=multiply(doc.parent_matrix(key),matrix(node.get("transform")))
    return a*px+c*py+e,b*px+d*py+f

def endpoints(doc,start,end,start_side,end_side,gap):
    if start==end or type(gap) not in (int,float) or not math.isfinite(gap) or not 0<=gap<=24:
        raise ValueError("Choose two distinct components and a gap of 0–24")
    x,y=point(doc,start,start_side);X,Y=point(doc,end,end_side)
    length=math.hypot(X-x,Y-y)
    if length<=2*gap+2:raise ValueError("Linked anchors are too close")
    u,v=(X-x)/length,(Y-y)/length
    # Canonicalize before building arrowheads, so metadata roundtrips exactly.
    def rounded(a,b):return tuple(float(format(v,".8g")) for v in (a,b))
    return rounded(x+gap*u,y+gap*v),rounded(X-gap*u,Y-gap*v)

def metadata(node):
    if not all(k in node.attrib for k in FIELDS):raise ValueError("Incomplete dynamic link metadata")
    a,b=node.get(START),node.get(END)
    if not a.startswith("#") or not b.startswith("#"):raise ValueError("Invalid link target")
    return a[1:],b[1:],node.get(START_SIDE),node.get(END_SIDE),float(node.get(GAP))

def sync(doc,*,verify=False):
    links=[node for node in doc.nodes.values() if is_link(node)]
    if not links:return
    if len(links)>MAX_LINKS:raise ValueError("Maximum 64 dynamic links per document")
    if doc.root.get("transform"):raise ValueError("Dynamic links require an untransformed canvas root")
    for node in links:
        if tag(node)!="path" or doc.parents.get(node) is not doc.root or node.get("transform"):
            raise ValueError("Dynamic links must remain top-level; detach before moving or grouping them")
        info=connector_info(node)
        start,end=endpoints(doc,*metadata(node))
        expected=attributes(start,end,info["kind"],info["color"],info["width"],info["head"])
        if any(node.get(k)!=v for k,v in expected.items()):
            if verify:raise ValueError("Saved dynamic connector does not match its anchors")
            if doc.is_locked(node.get("id")):raise ValueError("Unlock dynamic connector before changing its anchors")
            node.attrib.update(expected)

def insert(doc,start,end,*,start_side="right",end_side="left",gap=4.,kind="arrow",color="#333333",width=2.,head=10.):
    if doc.root.get("data-vs-locked")=="1" or any(doc.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
        raise ValueError("Unsupported or locked canvas root")
    if type(gap) not in (int,float):raise ValueError("Invalid gap")
    gap=float(format(gap,".10g"));width=float(format(width,".10g"));head=float(format(head,".10g"))
    a,b=endpoints(doc,start,end,start_side,end_side,gap)
    attrs=attributes(a,b,kind,color,width,head)
    occupied={n.get("id") for n in doc.root.iter()}
    i=1
    while f"vs-link-{i}" in occupied:i+=1
    key=f"vs-link-{i}"
    attrs.update({"id":key,START:"#"+start,END:"#"+end,START_SIDE:start_side,END_SIDE:end_side,GAP:format(gap,".10g")})
    doc.change(lambda:ET.SubElement(doc.root,"{"+NS+"}path",attrs))
    return key

def detach(doc,key):
    doc.require_editable(key);node=doc.nodes[key]
    if not is_link(node):raise ValueError("Select a dynamic link")
    def action():
        for field in FIELDS:node.attrib.pop(field,None)
    doc.change(action)
    return key
