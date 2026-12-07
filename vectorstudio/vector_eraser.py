"""Reviewed vector lasso eraser, limited to explicitly selected flat geometry.

Native path difference, not a bitmap, white overlay, or hidden-background inference.
The original remains available via undo. Unsupported paths fail closed.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET
import math
import numpy as np
from PIL import Image,ImageDraw
import pathops
from .svg_document import NS,tag,xml,render,matrix,multiply,inverse
from .polygon_cut import polygon,path_data
from .gradient_rebuild import shape
from .semantic_regions import refs

def propose(doc,keys,points):
    keys=list(dict.fromkeys(keys))
    if not 1<=len(keys)<=32:raise ValueError("Select 1–32 flat vector paths")
    parent,nodes=doc._scientific_siblings(keys)
    before=doc.preview();W,H=before.size
    if tuple(doc.viewbox)!=(0,0,W,H) or W*H>16_000_000:raise ValueError("Native registered canvas required")
    if set(doc.root.attrib)-{"viewBox","width","height","version","id","preserveAspectRatio"}:raise ValueError("Unsupported root presentation")
    points=[tuple(p) for p in points]
    polygon(points,(W,H))
    mask=Image.new("1",(W,H));ImageDraw.Draw(mask).polygon(points,fill=1)
    mask=np.asarray(mask,dtype=bool)
    if mask.mean()>.4:raise ValueError("Choose a smaller erase area")
    used=refs(doc.root)
    if any(n.get("id") in used for n in nodes):raise ValueError("Selected geometry is referenced elsewhere")
    root=deepcopy(doc.root)
    container=root if parent is doc.root else next(n for n in root.iter() if n.get("id")==parent.get("id"))
    copies={n.get("id"):n for n in container}
    changes=[];budget=0
    for node in nodes:
        key=node.get("id")
        clone=copies[key]
        if tag(node) not in {"path","rect"} or node.get("data-vs-object-set") or node.get("data-vs-scientific-object"):
            raise ValueError("Select plain polygon paths or rectangles, not a complete group")
        flat=deepcopy(node);flat.attrib.pop("transform",None)
        p,count=shape(flat);budget+=count
        if budget>80000:raise ValueError("Erase vertex budget exceeded")
        # Convert the user-drawn world polygon into the path's coordinates.
        a,b,c,d,e,f=inverse(multiply(doc.parent_matrix(key),matrix(node.get("transform"))))
        local=[(a*x+c*y+e,b*x+d*y+f) for x,y in points]
        if not all(math.isfinite(v) and abs(v)<1e6 for pt in local for v in pt):raise ValueError("Invalid local contour")
        cut=pathops.Path();cut.moveTo(*local[0])
        for pt in local[1:]:cut.lineTo(*pt)
        cut.close()
        inside=pathops.op(p,cut,pathops.PathOp.INTERSECTION)
        _,ni=path_data(inside)
        if not ni:continue
        outer=pathops.op(p,cut,pathops.PathOp.DIFFERENCE)
        data,nv=path_data(outer)
        if nv>count+4000:raise ValueError("Erase adds too many vertices")
        index=list(container).index(clone);container.remove(clone)
        if nv:
            attrs={k:v for k,v in clone.attrib.items() if k not in {"d","x","y","width","height","fill-rule"}}
            attrs.update(d=data,**{"fill-rule":"evenodd" if outer.fillType==pathops.FillType.EVEN_ODD else "nonzero"})
            container.insert(index,ET.Element("{"+NS+"}path",attrs))
        changes.append({"id":key,"fully_removed":not nv})
    if not changes:raise ValueError("No selected geometry intersects the eraser")
    after=render(root)
    if before.size!=after.size:raise ValueError("Canvas size changed")
    delta=np.any(np.asarray(before)!=np.asarray(after),axis=2)
    if not delta.any():raise ValueError("No visible change; check selected paths")
    if (delta&~mask).any():raise ValueError("Erase changes pixels outside contour; expand the contour or select a simpler path")
    return {"state":xml(doc.root),"root":root,"before":before,"after":after,
            "changes":changes,"changed_pixels":int(delta.sum()),"outside_changed_pixels":0,"box":Image.fromarray(mask).getbbox()}

def apply(doc,proposal,*,confirmed=False):
    if confirmed is not True or proposal["state"]!=xml(doc.root):raise ValueError("Review the current erase preview first")
    root=deepcopy(proposal["root"])
    def action():
        doc.root=root;doc._index()
        from .bio_links import sync
        sync(doc)
        if render(doc.root).tobytes()!=proposal["after"].tobytes():raise ValueError("Erase preview changed during application")
    doc.change(action)
    return proposal["changes"]
