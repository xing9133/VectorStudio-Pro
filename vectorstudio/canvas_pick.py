"""Native-alpha picking of traced paths and nested SVG objects.

Normal clicks stop at the first painted hit; Ctrl can enumerate overlap.
Deep picking preserves ancestor transforms, clipping and presentation.
"""
from copy import deepcopy
from collections import OrderedDict
import math,re
from xml.etree import ElementTree as ET
from .svg_document import render,tag,DEFS,NUM,xml
from .region_candidates import bounds
MAX_WORK=64_000_000
MAX_CANDIDATES=4096

def fast_bounds(node):
    # Cell Precision consists mainly of absolute M/L/Z compound polygons.
    # Their coordinate hull is conservative and does not require parsing
    # hundreds of thousands of path commands into Python objects.
    if any(node.get(k) is not None for k in ("marker","marker-start","marker-mid","marker-end","filter","mask","clip-path","style")):return None
    d=node.get("d","")
    if (tag(node)=="path" and d and len(d)<=16*1024*1024
        and node.get("stroke","none")=="none" and not len(node)
        and not any(node.get(k) is not None for k in ("transform","style","clip-path","mask","filter","marker","marker-start","marker-mid","marker-end","display","visibility","vector-effect"))
        and not re.search(r"[^MLZ0-9.eE+\-,\s]",d)):
        import numpy as np
        numbers=np.fromstring(" ".join(re.findall(NUM,d)),sep=" ")
        if numbers.size>=2 and numbers.size%2==0 and np.isfinite(numbers).all():
            pts=numbers.reshape(-1,2);lo=pts.min(axis=0);hi=pts.max(axis=0)
            return float(lo[0]),float(lo[1]),float(hi[0]),float(hi[1])
    return bounds(node)

def hits(doc,x,y,canvas,*,radius=0,deep=False,limit=None,scope=None):
    W,H=canvas;vx,vy,w,h=doc.viewbox
    if not all(math.isfinite(v) for v in (x,y,radius)) or not 0<=radius<=8:
        raise ValueError("Invalid pick position")
    if limit is not None and (type(limit) is not int or not 1<=limit<=MAX_CANDIDATES):raise ValueError("Invalid hit limit")
    if not (vx<=x<vx+w and vy<=y<vy+h):return []
    if W*H>16_000_000 or min(W,H)<=0:raise ValueError("Pick canvas exceeds limit")
    px,py=(x-vx)*W/w,(y-vy)*H/h
    left,top=max(0,math.floor(px-radius)),max(0,math.floor(py-radius))
    right,bottom=min(W,math.floor(px+radius)+1),min(H,math.floor(py+radius)+1)
    neutral=not(set(doc.root.attrib)-{"width","height","viewBox","version","id","preserveAspectRatio"})
    # Cache small exact-tile hit lists, never full per-object rasters.
    state=xml(doc.root);cached=getattr(doc,"_pick_bounds_cache",None)
    if cached is None or cached[0]!=state:
        cached=(state,{},OrderedDict());doc._pick_bounds_cache=cached
    cache,queries=cached[1:]
    query=(W,H,left,top,right,bottom,deep,limit,scope)
    if query in queries:
        queries.move_to_end(query)
        return list(queries[query])
    defs=[n for n in doc.root if tag(n) in DEFS]
    tile_width=max(1,right-left);tile_height=max(1,bottom-top)
    crop=(vx+left*w/W,vy+top*h/H,(right-left)*w/W,(bottom-top)*h/H)
    def candidates(parent,ancestors=()):
        for n in reversed(list(parent)):
            k=n.get("id")
            if k not in doc.nodes or doc.is_locked(k):continue
            if n.get("display")=="none" or n.get("visibility") in ("hidden","collapse"):continue
            # The structural graphics layer is a container, not one biological object.
            wrapper=tag(n)=="g" and (deep or (n.get("data-name")=="Graphics" and k.startswith("vs-graphics-layer")) or (n.get("data-name")=="Editable labels" and k.startswith("vs-editable-labels")))
            if wrapper:
                yield from candidates(n,(*ancestors,n));continue
            if any(v.get("data-vs-locked")=="1" for v in n.iter()):continue
            yield k,n,ancestors
    parent=doc.root;ancestors=()
    if scope is not None:
        parent=doc.nodes.get(scope)
        if parent is None or tag(parent)!="g":raise ValueError("Unknown object scope")
        chain=[];p=parent
        while p is not doc.root:
            if doc.is_locked(p.get("id")) or p.get("display")=="none" or p.get("visibility") in ("hidden","collapse"):
                return []
            chain.append(p);p=doc.parents[p]
        ancestors=tuple(reversed(chain))
    result=[];tested=0
    for key,node,parents in candidates(parent,ancestors):
        simple=neutral and all(not(set(p.attrib)-{"id","data-name","data-structure-kind"}) for p in parents)
        if simple:
            if key not in cache:cache[key]=fast_bounds(node)
            b=cache[key]
            if b:
                a,t,A,B=b
                if A<crop[0] or a>crop[0]+crop[2] or B<crop[1] or t>crop[1]+crop[3]:continue
        tested+=1
        if tested>MAX_CANDIDATES or tested*tile_width*tile_height>MAX_WORK:
            raise ValueError("Direct pick exceeds render budget; use object tree or region selection")
        attrs=dict(doc.root.attrib)
        attrs.update(width=str(tile_width),height=str(tile_height),viewBox=" ".join(format(v,".12g") for v in crop))
        root=ET.Element(doc.root.tag,attrs)
        for d in defs:root.append(deepcopy(d))
        target=root
        for parent in parents:
            target=ET.SubElement(target,parent.tag,dict(parent.attrib))
            for d in parent:
                if tag(d) in DEFS:target.append(deepcopy(d))
        target.append(deepcopy(node))
        im=render(root)
        if im.size!=(tile_width,tile_height):raise ValueError("Pick render size mismatch")
        if im.getchannel("A").getbbox():
            result.append(key)
            if limit is not None and len(result)>=limit:break
    if len(result)<=128:
        queries[query]=tuple(result);queries.move_to_end(query)
        while len(queries)>128:queries.popitem(last=False)
    return result
