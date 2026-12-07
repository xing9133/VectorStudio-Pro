"""Native guided connectors, local text and incremental registered assembly."""
import math
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np
from PIL import Image
from .svg_document import NS,SVGDocument,xml,render,white
from .manual_connector import attributes
from .text_table import validate_format
from .asset_svg import build_group
from .region_first import validate_box

S="{"+NS+"}"
def canvas(size):
    w,h=size
    return ET.Element(S+"svg",{"width":str(w),"height":str(h),"viewBox":f"0 0 {w} {h}"})

def new_document(size):
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/"blank.svg";p.write_bytes(xml(canvas(size)))
        return SVGDocument(p)

def _fresh(root):
    taken={n.get("id") for n in root.iter()};i=1
    while f"vs-mixed-{i}" in taken:i+=1
    return f"vs-mixed-{i}"

def _neutral(doc):
    if doc.root.get("data-vs-locked")=="1" or any(doc.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
        raise ValueError("Unsupported or locked root")
    w,h=doc.preview().size
    if tuple(doc.viewbox)!=(0,0,w,h):raise ValueError("Requires pixel-registered canvas")
    return w,h

def guided_path(points,*,curve=False,kind="arrow",color="#333333",width=2.,head=10.):
    """Polyline or quadratic Bezier with explicit user-defined control points."""
    if not 3<=len(points)<=32 or curve and len(points)!=3:raise ValueError("Choose 3 control points for a curve or 3–32 for a polyline")
    if any(len(p)!=2 or not all(math.isfinite(v) and abs(v)<=32000 for v in p) for p in points):raise ValueError("Invalid point")
    if any(math.dist(a,b)<.5 for a,b in zip(points,points[1:])):raise ValueError("Coincident control points")
    # Head is aligned with the final tangent, not the start-to-end chord.
    a,b=points[-2:];attrs=attributes(a,b,kind,color,width,head)
    if kind=="filled_arrow":raise ValueError("Guided paths currently use open heads or inhibition bars")
    def pt(p):return " ".join(format(v,".10g") for v in p)
    shaft="M "+pt(points[0])+(" Q "+pt(points[1])+" "+pt(points[2]) if curve else "".join(" L "+pt(p) for p in points[1:]))
    tail=attrs["d"][len("M "+pt(a)+" L "+pt(b)):]
    # Remove straight-connector metadata: generic native anchor editing applies.
    return {**{k:v for k,v in attrs.items() if not k.startswith("data-vs-")},"d":shaft+tail}

def add_guided(doc,points,*,confirmed=False,**opts):
    if confirmed is not True:raise ValueError("Review points and direction first")
    w,h=_neutral(doc)
    if any(not(0<=x<=w and 0<=y<=h) for x,y in points):raise ValueError("Points outside canvas")
    attrs=guided_path(points,**opts);key=_fresh(doc.root)
    doc.change(lambda:ET.SubElement(doc.root,S+"path",{"id":key,**attrs}))
    return key

def text_candidate(image,box,text,*,family="Arial",color="#222222",weight="normal"):
    x,y,X,Y=validate_box(image,box);w,h=X-x,Y-y
    if not isinstance(text,str) or not text.strip() or len(text)>200 or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff or ord(c) in (0xfffe,0xffff) for c in text):raise ValueError("Enter one valid label")
    validate_format({"font_family":family,"fill":color,"font_weight":weight})
    # Measure native ink on a padded viewport at the exact pixel scale.
    W,H=w+2*max(w,64),h+2*max(h,64)
    if W*H>12_000_000:raise ValueError("Text region too large")
    root=canvas((W,H));node=ET.SubElement(root,S+"text",{"x":str(W/2),"y":str(H/2),"text-anchor":"middle","font-family":family,"fill":color,"font-weight":weight})
    node.text=text;size=min(160.,max(4.,h))
    for _ in range(24):
        node.set("font-size",str(round(size,3)))
        b=render(root).getchannel("A").getbbox()
        if b and 0<b[0]<b[2]<W and 0<b[1]<b[3]<H and b[2]-b[0]<=w-2 and b[3]-b[1]<=h-2:break
        size*=.85
        if size<4:raise ValueError("Label does not fit or chosen font cannot render it")
    else:raise ValueError("Label does not fit")
    attrs=dict(node.attrib);attrs["x"]=str(round(W/2-(b[0]+b[2])/2+w/2,3));attrs["y"]=str(round(H/2-(b[1]+b[3])/2+h/2,3))
    local=canvas((w,h));n=ET.SubElement(local,S+"text",attrs);n.text=text
    preview=render(local);bounds=preview.getchannel("A").getbbox()
    if not bounds or bounds[0]<1 or bounds[1]<1 or bounds[2]>=w or bounds[3]>=h:raise ValueError("Text ink exceeds box")
    attrs["x"]=str(float(attrs["x"])+x);attrs["y"]=str(float(attrs["y"])+y)
    return {"box":tuple(box),"attrs":attrs,"text":text,"preview":preview,"font_size":size}

def add_text(doc,image,proposal,*,confirmed=False):
    if confirmed is not True or _neutral(doc)!=image.size:raise ValueError("Review registered text first")
    a=proposal["attrs"];q=text_candidate(image,proposal["box"],proposal["text"],family=a["font-family"],color=a["fill"],weight=a["font-weight"])
    if q["attrs"]!=a:raise ValueError("Text proposal changed")
    key=_fresh(doc.root)
    def change():
        n=ET.SubElement(doc.root,S+"text",{"id":key,**a});n.text=q["text"]
    doc.change(change);return key

def add_region(doc,image,result,*,confirmed=False):
    if confirmed is not True or _neutral(doc)!=image.size:raise ValueError("Review registered object first")
    x,y,X,Y=validate_box(image,tuple(result["report"]["source_box"]))
    ref=result["reference"].convert("RGBA");preview=result["preview"]
    if ref.size!=(X-x,Y-y) or preview.size!=ref.size:raise ValueError("Crop registration mismatch")
    rgba=np.asarray(ref);mask=rgba[:,:,3]==255
    if not mask.any() or not np.isin(rgba[:,:,3],[0,255]).all():raise ValueError("Invalid reviewed mask")
    if not np.array_equal(np.asarray(white(image.crop((x,y,X,Y))))[mask],rgba[:,:,:3][mask]):raise ValueError("Wrong original image")
    asset=ET.fromstring(result["svg"])
    for n in asset.iter():
        for k in ("data-vs-scientific-object","data-structure-kind","data-name"):n.attrib.pop(k,None)
    root=deepcopy(doc.root);group=build_group(xml(asset),root,(x,y,X,Y),visible_fit=False)
    group.set("data-vs-scientific-object","candidate");group.set("data-name","Region-first assembly object")
    isolated=canvas(image.size);isolated.append(deepcopy(group))
    expected=Image.new("RGBA",image.size);expected.paste(preview,(x,y))
    if render(isolated).tobytes()!=expected.tobytes():raise ValueError("Registered object preview differs")
    before=doc.preview();root.append(group);after=render(root)
    delta=np.any(np.asarray(before)!=np.asarray(after),axis=2)
    support=np.asarray(expected)[:,:,3]>0
    if (delta&~support).any():raise ValueError("Unexpected outside-object changes")
    # Explicit painter order: later objects are on top. No background guessing.
    def change():
        doc.root=root;doc._index()
        from .bio_links import sync
        sync(doc)
        if render(doc.root).tobytes()!=after.tobytes():raise ValueError("Assembly preview changed")
    doc.change(change)
    return group.get("id")
