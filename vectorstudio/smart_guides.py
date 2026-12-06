"""Bounded, read-only alignment candidates and deterministic drag snapping."""
from copy import deepcopy
from xml.etree import ElementTree as ET
import math
from .svg_document import tag,DEFS,render

def candidates(doc,selected,size):
    W,H=size;vx,vy,w,h=doc.viewbox
    if W*H>8_000_000 or min(W,H)<=0:return []
    selected=set(selected)
    # Only root selections have an unambiguous independent guide box.
    if any(doc.parents.get(doc.nodes.get(k)) is not doc.root for k in selected):return []
    defs=[n for n in doc.root if tag(n) in DEFS]
    jobs=[n for n in doc.root if n.get("id") in doc.nodes and n.get("id") not in selected and n.get("display")!="none"]
    limit=min(80,48_000_000//(W*H))
    # No arbitrary truncation: make skipped coverage explicit to caller.
    if len(jobs)>limit:raise ValueError("Too many guide objects; use grid snapping or simplify groups")
    result=[]
    for node in jobs:
        root=ET.Element(doc.root.tag,dict(doc.root.attrib))
        for d in defs:root.append(deepcopy(d))
        root.append(deepcopy(node))
        im=render(root)
        if im.size!=size:raise ValueError("Guide render size mismatch")
        b=im.getchannel("A").getbbox()
        if b:
            x,y,X,Y=b
            result.append((vx+x*w/W,vy+y*h/H,vx+X*w/W,vy+Y*h/H))
    return result

def snap(box,dx,dy,targets,tolx,toly):
    if not all(math.isfinite(v) for v in (*box,dx,dy,tolx,toly)) or min(tolx,toly)<0:
        raise ValueError("Invalid guide geometry")
    def axis(lo,hi,delta,index,tolerance):
        moving=(lo+delta,(lo+hi)/2+delta,hi+delta)
        choices=[]
        for j,b in enumerate(targets):
            a,z=b[index],b[index+2]
            for k,anchor in enumerate((a,(a+z)/2,z)):
                for i,m in enumerate(moving):
                    distance=anchor-m
                    if abs(distance)<=tolerance:choices.append((abs(distance),i!=k,j,k,i,distance,anchor))
        if not choices:return delta,None
        best=min(choices);return delta+best[-2],best[-1]
    x,y,X,Y=box
    dx,gx=axis(x,X,dx,0,tolx)
    dy,gy=axis(y,Y,dy,1,toly)
    return dx,dy,gx,gy

def zoom_anchor(old_origin,old_size,new_size,center,pointer,offset):
    """Keep the same image coordinate under the pointer on a zoom change."""
    if min(*old_size,*new_size)<=0:raise ValueError("Invalid zoom size")
    return tuple(pointer[i]-(pointer[i]-old_origin[i])*new_size[i]/old_size[i]-(center[i]-new_size[i]/2) for i in range(2))
