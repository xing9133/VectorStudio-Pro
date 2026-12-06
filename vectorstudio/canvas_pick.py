"""Bounded native-alpha hit testing for root-level SVG objects.

A hit describes isolated painted geometry, not semantic object recognition.
Objects are returned in reverse painter order, including covered objects.
"""
from copy import deepcopy
import math
from xml.etree import ElementTree as ET
from .svg_document import render,tag,DEFS
from .region_candidates import bounds

MAX_WORK=64_000_000
MAX_CANDIDATES=4096

def hits(doc,x,y,canvas,*,radius=0):
    W,H=canvas
    vx,vy,w,h=doc.viewbox
    if not all(math.isfinite(v) for v in (x,y,radius)) or not 0<=radius<=8:
        raise ValueError("Invalid pick position")
    if not (vx<=x<vx+w and vy<=y<vy+h):return []
    if W*H>16_000_000 or min(W,H)<=0:raise ValueError("Pick canvas exceeds limit")
    px,py=(x-vx)*W/w,(y-vy)*H/h
    left,top=max(0,math.floor(px-radius)),max(0,math.floor(py-radius))
    right,bottom=min(W,math.floor(px+radius)+1),min(H,math.floor(py+radius)+1)
    # Bounds are used only for simple absolute geometry under a neutral root.
    neutral=not(set(doc.root.attrib)-{"width","height","viewBox","version","id"})
    cached=getattr(doc,"_pick_bounds_cache",None)
    if cached is None or cached[0]!=getattr(doc,"_revision",0):
        cached=(getattr(doc,"_revision",0),{id(node):bounds(node) for node in doc.root})
        doc._pick_bounds_cache=cached
    box_by_node=cached[1]
    defs=[n for n in doc.root if tag(n) in DEFS]
    jobs=[]
    for node in reversed(list(doc.root)):
        key=node.get("id")
        if key not in doc.nodes or doc.is_locked(key) or any(n.get("data-vs-locked")=="1" for n in node.iter()):continue
        if node.get("display")=="none" or node.get("visibility") in {"hidden","collapse"}:continue
        b=None
        if neutral and node.get("stroke","none")=="none" and not any(k in node.attrib for k in ("filter","mask","clip-path","marker","marker-start","marker-mid","marker-end","style")):
            b=box_by_node.get(id(node))
        if b:
            a,t,A,B=b
            if A<vx+left*w/W or a>vx+right*w/W or B<vy+top*h/H or t>vy+bottom*h/H:continue
        jobs.append((key,node))
    tile_width=max(1,right-left);tile_height=max(1,bottom-top)
    if len(jobs)>MAX_CANDIDATES or len(jobs)*tile_width*tile_height>MAX_WORK:
        raise ValueError("Direct pick exceeds render budget; use object tree or region selection")
    # Isolate each candidate in the tiny pointer neighborhood. Rendering every
    # candidate at full canvas resolution made dense traced SVGs impossible to
    # pick even when only one screen pixel was involved.
    crop_view=(vx+left*w/W,vy+top*h/H,
               (right-left)*w/W,(bottom-top)*h/H)
    result=[]
    for key,node in jobs:
        attrs=dict(doc.root.attrib)
        attrs.update(width=str(tile_width),height=str(tile_height),
                     viewBox=" ".join(format(v,".12g") for v in crop_view))
        root=ET.Element(doc.root.tag,attrs)
        for d in defs:root.append(deepcopy(d))
        root.append(deepcopy(node))
        im=render(root)
        if im.size!=(tile_width,tile_height):raise ValueError("Pick render size mismatch")
        if im.getchannel("A").getbbox():result.append(key)
    return result
