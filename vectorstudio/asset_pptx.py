"""Extract original SVG, simple native shapes and supported DrawingML groups.

The original deck is never modified. Unsupported objects are reported whole;
raster fallbacks are never imported as vectors.
"""
import io,math,posixpath,re
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from .asset_svg import MAX_ASSET,T,normalize
from .svg_document import xml
from .asset_library import Library
from .ppt_native import group_svg

A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
P="{http://schemas.openxmlformats.org/presentationml/2006/main}"
R="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
ASVG="{http://schemas.microsoft.com/office/drawing/2016/SVG/main}"
REL="{http://schemas.openxmlformats.org/package/2006/relationships}"
MAX_ZIP=256*1024*1024
MAX_XML=8*1024*1024
EMU=9525
def read(z,name,limit):
    i=z.getinfo(name)
    if i.file_size>limit or i.flag_bits&1:raise ValueError("Oversized or encrypted PPTX part")
    with z.open(i) as f:raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError("PPTX part exceeds limit")
    return raw
def parse(z,name):
    raw=read(z,name,MAX_XML).decode("utf-8-sig")
    if re.search(r"<!DOCTYPE|<!ENTITY",raw,re.I):raise ValueError("Unsupported PPTX XML declaration")
    return ET.fromstring(raw)
def relation(z,slide):
    rels=posixpath.join(posixpath.dirname(slide),"_rels",posixpath.basename(slide)+".rels")
    if rels not in z.namelist():return {}
    result={}
    for item in parse(z,rels):
        if item.tag!=REL+"Relationship" or item.get("TargetMode")=="External":continue
        target=item.get("Target","")
        if not target or "\\" in target or ":" in target or "?" in target or "#" in target:continue
        name=posixpath.normpath(posixpath.join(posixpath.dirname(slide),target.lstrip("/"))) if not target.startswith("/") else posixpath.normpath(target.lstrip("/"))
        if name.startswith("ppt/media/") and name.lower().endswith(".svg"):result[item.get("Id")]=name
    return result
def simple_color(node,default=None):
    if node is None:return default
    if node.find(A+"noFill") is not None:return "none"
    solid=node.find(A+"solidFill")
    if solid is None:raise ValueError("No explicit supported fill")
    color=solid.find(A+"srgbClr")
    if color is None or len(color) or len(solid)!=1 or not re.fullmatch("[0-9A-Fa-f]{6}",color.get("val","")):raise ValueError("Theme/transformed color unsupported")
    return "#"+color.get("val")
def native_shape(shape):
    props=shape.find(P+"spPr")
    if props is None:raise ValueError("Missing shape properties")
    if shape.find(P+"style") is not None: # style references can override unassigned properties
        # Explicit colors are still supported; never guess theme effects.
        style=shape.find(P+"style")
        if any(n.tag==A+"effectRef" and n.get("idx","0")!="0" for n in style):raise ValueError("Theme effect unsupported")
    xfrm=props.find(A+"xfrm")
    if xfrm is None or any(xfrm.get(k,"0") not in {"0","false"} for k in ("rot","flipH","flipV")):raise ValueError("Rotated/flipped native shape unsupported")
    ext=xfrm.find(A+"ext")
    if ext is None:raise ValueError("Missing shape size")
    w,h=(int(ext.get(k,"0"))/EMU for k in ("cx","cy"))
    if not all(math.isfinite(v) and 2<=v<=32000 for v in (w,h)):raise ValueError("Invalid shape size")
    geom=props.find(A+"prstGeom")
    if geom is None:raise ValueError("Custom geometry unsupported")
    kind=geom.get("prst");av=geom.find(A+"avLst")
    if av is not None and len(av):raise ValueError("Custom shape adjustments unsupported")
    allowed={A+k for k in ("xfrm","prstGeom","solidFill","noFill","ln")}
    if any(n.tag not in allowed for n in props):raise ValueError("Complex shape fill/effect unsupported")
    tx=shape.find(P+"txBody")
    if tx is not None and any((t.text or "").strip() for t in tx.iter(A+"t")):raise ValueError("Native shape text layout unsupported in this version")
    fill=simple_color(props)
    ln=props.find(A+"ln")
    if ln is None:raise ValueError("Implicit theme line unsupported")
    stroke=simple_color(ln)
    if any(n.tag not in {A+"solidFill",A+"noFill"} for n in ln):raise ValueError("Complex line style unsupported")
    width=int(ln.get("w","9525"))/EMU
    if not 0<=width<=100:raise ValueError("Invalid stroke width")
    pad=max(width/2,1)
    root=ET.Element(T("svg"),{"width":str(w+2*pad),"height":str(h+2*pad),"viewBox":f"{-pad} {-pad} {w+2*pad} {h+2*pad}"})
    attrs={"fill":fill,"stroke":stroke,"stroke-width":str(width)}
    if kind=="rect":ET.SubElement(root,T("rect"),{**attrs,"width":str(w),"height":str(h)})
    elif kind=="ellipse":ET.SubElement(root,T("ellipse"),{**attrs,"cx":str(w/2),"cy":str(h/2),"rx":str(w/2),"ry":str(h/2)})
    elif kind=="diamond":ET.SubElement(root,T("polygon"),{**attrs,"points":f"{w/2},0 {w},{h/2} {w/2},{h} 0,{h/2}"})
    else:raise ValueError("Unsupported native preset: "+str(kind))
    return xml(root)

def extract(path,library,*,source_record=None,category=None):
    path=Path(path)
    if path.suffix.lower()!=".pptx" or path.stat().st_size>MAX_ZIP:raise ValueError("Choose a PPTX up to 256 MiB (legacy PPT not supported)")
    stats={"scanned":0,"added":0,"duplicates":0,"rejected":0,"embedded_svg":0,"native_shapes":0,"native_groups":0,"native_freeforms":0,"errors":[],"truncated":False}
    with ZipFile(path) as z:
        infos=z.infolist()
        if len(infos)>20000 or len({i.filename for i in infos})!=len(infos):raise ValueError("Invalid PPTX archive entries")
        slides=sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)),key=lambda n:int(re.search(r"slide(\d+)\.xml$",n)[1]))
        for slide in slides:
            root=parse(z,slide);rels=relation(z,slide)
            tree=root.find(".//"+P+"spTree")
            if tree is None:continue
            titles=[" ".join(t.text or "" for t in node.iter(A+"t")).strip() for node in tree if node.tag==P+"sp"]
            title=next((v for v in titles if 1<=len(v)<=120 and "Servier Medical Art" not in v),"")
            for node in tree:
                if node.tag not in {P+"pic",P+"sp",P+"grpSp",P+"graphicFrame",P+"cxnSp"}:continue
                if stats["scanned"]>=5000:stats["truncated"]=True;return stats
                stats["scanned"]+=1
                name=next((v.get("name","") for v in node.iter(P+"cNvPr")),"")[:150] or f"Object {stats['scanned']}"
                if title:name=(title+" · "+name)[:200]
                try:
                    if node.tag==P+"pic":
                        blip=node.find(".//"+ASVG+"svgBlip")
                        if blip is None:raise ValueError("Picture has no embedded original SVG")
                        target=rels.get(blip.get(R+"embed"))
                        if not target:raise ValueError("External or missing SVG part")
                        data=read(z,target,MAX_ASSET);kind="embedded_svg"
                        # Import the original SVG rather than the cropped/rotated slide rendering.
                    elif node.tag==P+"grpSp" or node.tag==P+"cxnSp" or (node.tag==P+"sp" and node.find(P+"spPr/"+A+"custGeom") is not None):
                        data=group_svg(node);kind="native_groups" if node.tag==P+"grpSp" else "native_freeforms"
                        data,im=normalize(data);bounds=im.getchannel("A").getbbox()
                        if not bounds or bounds[0]==0 or bounds[1]==0 or bounds[2]==im.width or bounds[3]==im.height:
                            raise ValueError("Potential clipping at asset viewport; original retained")
                    elif node.tag==P+"sp":data=native_shape(node);kind="native_shapes"
                    else:raise ValueError("Unsupported SmartArt/graphic frame")
                    provenance,license=source_record or ("Local "+path.name[:100],"Unknown; user must verify")
                    _,new=library.add(data,name,category or "PPTX素材",name,(provenance+" / "+Path(slide).stem+" / "+kind)[:512],license)
                    stats[kind]+=1;stats["added" if new else "duplicates"]+=1
                except Exception as exc:
                    stats["rejected"]+=1
                    if len(stats["errors"])<25:stats["errors"].append({"name":name,"reason":str(exc)[:160]})
    return stats
