"""Local manual outlined-label replacement without whole-image retracing.

Only explicitly selected paths are erased, and all unselected SVG nodes are
preserved. New label is a real editable text node, not a vector glyph path.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET
import math
import numpy as np
from .svg_document import NS,xml,render,tag
from .vector_eraser import propose as erase
from .text_table import validate_format

def propose(doc,keys,box,text,*,family="Arial",color="#222222",weight="normal"):
    if not isinstance(text,str) or not text.strip() or len(text)>200 or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff or ord(c) in (0xfffe,0xffff) for c in text):
        raise ValueError("Enter a valid single-line label")
    validate_format({"font_family":family,"fill":color,"font_weight":weight})
    W,H=doc.preview().size
    if len(box)!=4 or any(not math.isfinite(v) for v in box):raise ValueError("Invalid label rectangle")
    x,y,X,Y=map(round,box)
    if not (0<=x<X<=W and 0<=y<Y<=H and X-x>=8 and Y-y>=6):raise ValueError("Select a larger label rectangle")
    # The eraser accepts only supported, editable, unreferenced sibling paths.
    q=erase(doc,keys,[(x,y),(X,y),(X,Y),(x,Y)])
    root=deepcopy(q["root"])
    occupied={n.get("id") for n in root.iter()}
    i=1
    while f"vs-manual-text-{i}" in occupied:i+=1
    key=f"vs-manual-text-{i}"
    # Render isolated native text at the real canvas scale. Center its actual
    # ink bounds and shrink until it fits inside the reviewed rectangle.
    isolated=ET.Element(root.tag,dict(root.attrib))
    label=ET.SubElement(isolated,"{"+NS+"}text",{"id":key,"x":str(x+1),"y":str(Y-2),
        "font-family":family,"font-weight":weight,"fill":color})
    label.text=text
    size=min(160.,max(4.,(Y-y)*.95))
    success=False
    for _ in range(14):
        label.set("x",str(x+1));label.set("y",str(Y-2));label.set("font-size",str(round(size,3)))
        bounds=render(isolated).getchannel("A").getbbox()
        if bounds is None:raise ValueError("Text cannot be rendered with the chosen font")
        l,t,r,b=bounds
        # Measure in a larger viewport if initial text hits the canvas edge:
        # instead shrink and retry, not assume a truncated width fits.
        if l<=0 or r>=W or t<=0 or b>=H or r-l>X-x-2 or b-t>Y-y-2:
            size*=.8
            if size<4:break
            continue
        label.set("x",str(round(x+1+(X-x-2-(r-l))/2-(l-(x+1)),3)))
        label.set("y",str(round(Y-2+(y+Y-t-b)/2,3)))
        actual=render(isolated).getchannel("A").getbbox()
        if actual and x<=actual[0] and y<=actual[1] and actual[2]<=X and actual[3]<=Y:
            success=True;break
        size*=.8
        if size<4:break
    if not success:raise ValueError("New text does not fit; widen the label rectangle or shorten the text")
    root.append(deepcopy(label))
    before=q["before"];after=render(root)
    allowed=np.zeros((H,W),bool);allowed[y:Y,x:X]=True
    # Strict check for both cleared and replaced images.
    for im in (q["after"],after):
        if (np.any(np.asarray(before)!=np.asarray(im),axis=2)&~allowed).any():
            raise ValueError("Label change exceeds selected rectangle")
    return {"state":q["state"],"root":root,"before":before,"cleared":q["after"],"after":after,
            "key":key,"box":(x,y,X,Y),"font_size":float(label.get("font-size")),"changes":q["changes"],"outside_changed_pixels":0}

def apply(doc,proposal,*,confirmed=False):
    if confirmed is not True or proposal["state"]!=xml(doc.root):
        raise ValueError("Review the unchanged manual label proposal first")
    def action():
        doc.root=deepcopy(proposal["root"]);doc._index()
        from .bio_links import sync
        sync(doc)
        if render(doc.root).tobytes()!=proposal["after"].tobytes():
            raise ValueError("Label preview changed during application")
    doc.change(action)
    return proposal["key"]
