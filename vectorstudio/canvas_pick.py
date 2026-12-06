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
MAX_CANDIDATES=96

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
    defs=[n for n in doc.root if tag(n) in DEFS]
    jobs=[]
    for node in reversed(list(doc.root)):
        key=node.get("id")
        if key not in doc.nodes or doc.is_locked(key) or any(n.get("data-vs-locked")=="1" for n in node.iter()):continue
        if node.get("display")=="none" or node.get("visibility") in {"hidden","collapse"}:continue
        b=None
        if neutral and node.get("stroke","none")=="none" and not any(k in node.attrib for k in ("filter","mask","clip-path","marker","marker-start","marker-mid","marker-end","style")):
            b=bounds(node)
        if b:
            a,t,A,B=b
            if A<vx+left*w/W or a>vx+right*w/W or B<vy+top*h/H or t>vy+bottom*h/H:continue
        jobs.append((key,node))
    if len(jobs)>MAX_CANDIDATES or len(jobs)*W*H>MAX_WORK:
        raise ValueError("Direct pick exceeds render budget; use object tree or region selection")
    result=[]
    for key,node in jobs:
        root=ET.Element(doc.root.tag,dict(doc.root.attrib))
        for d in defs:root.append(deepcopy(d))
        root.append(deepcopy(node))
        im=render(root)
        if im.size!=(W,H):raise ValueError("Pick render size mismatch")
        if im.getchannel("A").crop((left,top,right,bottom)).getbbox():result.append(key)
    return result
