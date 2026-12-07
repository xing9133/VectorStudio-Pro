"""Explicit local vector background patch above a selected layer.

This is a user-selected visual repair, never recovery of hidden biology.
No raster insertion. The patch remains an independently editable path.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET
import re
import numpy as np
from PIL import Image
from .svg_document import NS,tag,xml,render
from .polygon_cut import polygon,path_data
from .vector_eraser import _native_mask
S="{"+NS+"}"

def propose(doc,anchor,points,color,*,end_color=None,gradient_points=None):
    doc.require_editable(anchor)
    node=doc.nodes[anchor]
    if doc.parents.get(node) is not doc.root or tag(node) not in {"path","rect","ellipse","circle","polygon"} or node.get("data-vs-object-set"):
        raise ValueError("Select a root-level background shape as the patch layer anchor")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}",color) or (end_color is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}",end_color)):
        raise ValueError("Choose RGB hex colors")
    before=doc.preview();W,H=before.size
    if gradient_points is not None:
        import math
        if end_color is None or len(gradient_points)!=2 or any(len(p)!=2 or not all(math.isfinite(v) for v in p) or not (0<=p[0]<=W and 0<=p[1]<=H) for p in gradient_points):
            raise ValueError("Invalid gradient sample points")
        if math.dist(*gradient_points)<2:raise ValueError("Gradient sample points are too close")
    if tuple(doc.viewbox)!=(0,0,W,H) or W*H>16_000_000 or set(doc.root.attrib)-{"viewBox","width","height","version","id","preserveAspectRatio"}:
        raise ValueError("Native registered canvas required")
    cut=polygon(points,(W,H))
    mask=_native_mask(doc.root,cut)
    if not mask.any() or mask.mean()>.25:raise ValueError("Choose a smaller patch area")
    # In particular, never place a patch above an existing scientific group
    # or a native text layer that it might conceal.
    root=deepcopy(doc.root);index=list(doc.root).index(node)
    if any(tag(n)=="text" or n.get("data-vs-scientific-object") or any(tag(c)=="text" for c in n.iter()) for n in list(doc.root)[:index+1]):
        raise ValueError("Select a background layer below existing object and text layers")
    occupied={n.get("id") for n in root.iter()}
    serial=1
    while f"vs-background-patch-{serial}" in occupied or f"vs-background-gradient-{serial}" in occupied:serial+=1
    key=f"vs-background-patch-{serial}";fill=color
    data,_=path_data(cut)
    if end_color is not None:
        gid=f"vs-background-gradient-{serial}"
        defs=ET.Element(S+"defs")
        attrs={"id":gid,"x1":"0%","y1":"0%","x2":"100%","y2":"0%"}
        if gradient_points is not None:
            (x,y),(X,Y)=gradient_points
            attrs.update(gradientUnits="userSpaceOnUse",x1=str(x),y1=str(y),x2=str(X),y2=str(Y))
        g=ET.SubElement(defs,S+"linearGradient",attrs)
        ET.SubElement(g,S+"stop",{"offset":"0%","stop-color":color})
        ET.SubElement(g,S+"stop",{"offset":"100%","stop-color":end_color})
        root.insert(index+1,defs);index+=1;fill="url(#"+gid+")"
    patch=ET.Element(S+"path",{"id":key,"data-name":"Local background repair","d":data,"fill":fill})
    root.insert(index+1,patch)
    after=render(root);changed=np.any(np.asarray(before)!=np.asarray(after),axis=2)
    if not changed.any():raise ValueError("Patch produces no visible change")
    if (changed&~mask).any():raise ValueError("Patch changes pixels outside its contour")
    return {"state":xml(doc.root),"root":root,"before":before,"after":after,
            "key":key,"changed_pixels":int(changed.sum()),"outside_changed_pixels":0,"box":Image.fromarray(mask).getbbox()}

def apply(doc,proposal,*,confirmed=False):
    if confirmed is not True or proposal["state"]!=xml(doc.root):raise ValueError("Review the current repair preview first")
    def action():
        doc.root=deepcopy(proposal["root"]);doc._index()
        from .bio_links import sync
        sync(doc)
        if render(doc.root).tobytes()!=proposal["after"].tobytes():raise ValueError("Repair preview changed during application")
    doc.change(action)
    return proposal["key"]
