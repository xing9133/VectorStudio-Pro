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

def _ring(points):
    p=pathops.Path();p.moveTo(*points[0])
    for pt in points[1:]:p.lineTo(*pt)
    p.close()
    return p

def brush_path(points,radius,size):
    """Union of polygonal round caps and swept segments, native SVG geometry."""
    W,H=size
    points=[tuple(p) for p in points]
    if not 1<=len(points)<=256 or not math.isfinite(radius) or not 1<=radius<=64:
        raise ValueError("Use 1–256 brush samples and radius 1–64 px")
    if any(len(p)!=2 or not all(math.isfinite(v) for v in p) or not (0<=p[0]<=W and 0<=p[1]<=H) for p in points):
        raise ValueError("Brush points outside canvas")
    result=None
    def add(p):
        nonlocal result
        result=p if result is None else pathops.op(result,p,pathops.PathOp.UNION)
    for x,y in points:
        add(_ring([(x+radius*math.cos(i*math.tau/24),y+radius*math.sin(i*math.tau/24)) for i in range(24)]))
    for (x,y),(X,Y) in zip(points,points[1:]):
        length=math.hypot(X-x,Y-y)
        if length<1e-8:continue
        u,v=-(Y-y)*radius/length,(X-x)*radius/length
        add(_ring([(x-u,y-v),(X-u,Y-v),(X+u,Y+v),(x+u,y+v)]))
    return result

def _native_mask(root,cut):
    data,n=path_data(cut)
    if not n or n>12000:raise ValueError("Erase contour complexity exceeds limit")
    canvas=ET.Element(root.tag,dict(root.attrib))
    ET.SubElement(canvas,"{"+NS+"}path",{"d":data,"fill":"#000000","fill-rule":"evenodd" if cut.fillType==pathops.FillType.EVEN_ODD else "nonzero"})
    return np.asarray(render(canvas))[:,:,3]>0

def propose(doc,keys,points):
    before=doc.preview()
    points=[tuple(p) for p in points]
    cut=polygon(points,before.size)
    mask=Image.new("1",before.size);ImageDraw.Draw(mask).polygon(points,fill=1)
    return _propose(doc,keys,cut,np.asarray(mask,dtype=bool),before)

def propose_brush(doc,keys,points,radius):
    before=doc.preview()
    cut=brush_path(points,radius,before.size)
    return _propose(doc,keys,cut,_native_mask(doc.root,cut),before)

def propose_strokes(doc,keys,strokes):
    """Union independent strokes without joining their endpoints; one undo."""
    if not 1<=len(strokes)<=16 or sum(len(s["points"]) for s in strokes)>512:
        raise ValueError("Use 1–16 strokes and at most 512 total samples")
    before=doc.preview()
    cut=None
    for stroke in strokes:
        part=brush_path(stroke["points"],stroke["radius"],before.size)
        cut=part if cut is None else pathops.op(cut,part,pathops.PathOp.UNION)
    proposal=_propose(doc,keys,cut,_native_mask(doc.root,cut),before)
    proposal["stroke_count"]=len(strokes)
    return proposal


def _propose(doc,keys,world_cut,mask,before):
    keys=list(dict.fromkeys(keys))
    if not 1<=len(keys)<=32:raise ValueError("Select 1–32 flat vector paths")
    parent,nodes=doc._scientific_siblings(keys)
    W,H=before.size
    if tuple(doc.viewbox)!=(0,0,W,H) or W*H>16_000_000:raise ValueError("Native registered canvas required")
    if set(doc.root.attrib)-{"viewBox","width","height","version","id","preserveAspectRatio"}:raise ValueError("Unsupported root presentation")
    if mask.shape!=(H,W) or not mask.any():raise ValueError("Empty erase contour")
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
        cut=pathops.Path();cut.fillType=world_cut.fillType
        for verb,pts in world_cut:
            if verb==pathops.PathVerb.CLOSE:cut.close();continue
            if verb not in (pathops.PathVerb.MOVE,pathops.PathVerb.LINE):raise ValueError("Unsupported brush geometry")
            x,y=pts[0];local=(a*x+c*y+e,b*x+d*y+f)
            if not all(math.isfinite(v) and abs(v)<1e6 for v in local):raise ValueError("Invalid local contour")
            (cut.moveTo if verb==pathops.PathVerb.MOVE else cut.lineTo)(*local)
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
