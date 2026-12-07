"""Restricted clipped axis-aligned linear gradient mapping to native DrawingML.
The SVG keeps the original user-space gradient. The OOXML adapter resamples
only the boundary stops to the new shape extent (8-bit color/OOXML position
quantization); independent Office visual review remains necessary.
"""
import math,re
from copy import deepcopy
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from .svg_document import NS,tag,xml

S="{"+NS+"}"
A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
P="{http://schemas.openxmlformats.org/presentationml/2006/main}"
HEX=re.compile(r"#[0-9a-fA-F]{6}")
PLACEHOLDER="#fe01fd"

def fraction(v):
    x=float(v[:-1])/100 if v.endswith("%") else float(v)
    if not math.isfinite(x) or not 0<=x<=1:raise ValueError("Unsupported gradient fraction")
    return x

def gradient_definition(node,bounds,new_bounds,new_id,world):
    if tag(node)!="linearGradient" or set(node.attrib)-{"id","gradientUnits","x1","y1","x2","y2","spreadMethod"} or node.get("gradientUnits","objectBoundingBox")!="objectBoundingBox" or node.get("spreadMethod","pad")!="pad":
        raise ValueError("Only simple object-box linear gradients supported")
    if not(world[0]>0 and world[3]>0 and world[1]==world[2]==0):raise ValueError("Rotated or reflected gradients unsupported")
    x,y,X,Y=[fraction(node.get(k,v)) for k,v in (("x1","0"),("y1","0"),("x2","1"),("y2","0"))]
    if (x,X)==(0,1) and y==Y:axis=0;angle=0
    elif (y,Y)==(0,1) and x==X:axis=1;angle=90
    else:raise ValueError("Only increasing full-axis gradients supported")
    stops=[]
    for n in node:
        if tag(n)!="stop" or len(n) or set(n.attrib)-{"offset","stop-color","stop-opacity"} or float(n.get("stop-opacity","1"))!=1 or not HEX.fullmatch(n.get("stop-color","")):
            raise ValueError("Only opaque explicit RGB gradient stops supported")
        rgb=n.get("stop-color")[1:]
        stops.append((fraction(n.get("offset","0")),tuple(int(rgb[i:i+2],16) for i in (0,2,4))))
    if not 2<=len(stops)<=32 or stops[0][0]!=0 or stops[-1][0]!=1 or any(a[0]>=b[0] for a,b in zip(stops,stops[1:])):
        raise ValueError("Gradient needs strictly increasing full-axis stops")
    l,t,r,b=bounds;w=r-l;h=b-t
    if min(w,h)<=0:raise ValueError("Empty original gradient extent")
    fixed=deepcopy(node);fixed.set("id",new_id);fixed.set("gradientUnits","userSpaceOnUse")
    for k,v in (("x1",l+x*w),("y1",t+y*h),("x2",l+X*w),("y2",t+Y*h)):fixed.set(k,format(v,".15g"))
    low=(new_bounds[axis]-bounds[axis])/(bounds[axis+2]-bounds[axis])
    high=(new_bounds[axis+2]-bounds[axis])/(bounds[axis+2]-bounds[axis])
    if not -1e-7<=low<high<=1+1e-7:raise ValueError("Clipped gradient bounds invalid")
    low=max(0.,low);high=min(1.,high)
    def at(z):
        for (a,c),(b,d) in zip(stops,stops[1:]):
            if a<=z<=b:
                f=(z-a)/(b-a);return tuple(round(u+(v-u)*f) for u,v in zip(c,d))
        raise ValueError("Gradient boundary outside stops")
    cropped=[(low,at(low)),*((z,c) for z,c in stops if low<z<high),(high,at(high))]
    spec={"angle":angle,"stops":[[float((z-low)/(high-low)),''.join(f"{v:02X}" for v in c)] for z,c in cropped]}
    if any(round(a[0]*100000)>=round(b[0]*100000) for a,b in zip(spec["stops"],spec["stops"][1:])):
        raise ValueError("Gradient stops too close for OOXML")
    return fixed,spec

def prepare_geometry(data,specs):
    """Return strictly validated geometry-only transport and ordinal fill specs."""
    if not specs:return data,{}
    root=ET.fromstring(data);found={};leaves=[]
    def walk(n):
        if tag(n)=="defs":return
        if tag(n) in {"rect","path","circle","ellipse","line","polyline","polygon","text"}:leaves.append(n)
        else:
            for c in n:walk(c)
    walk(root)
    for i,n in enumerate(leaves):
        key=n.get("id")
        if key in specs:
            if key in found or n.get("fill")!="url(#"+specs[key]["gradient_id"]+")":raise ValueError("Gradient transport binding mismatch")
            found[key]=i;n.set("fill",PLACEHOLDER)
    if set(found)!=set(specs):raise ValueError("Missing gradient geometry")
    refs={v for n in root.iter() for v in n.attrib.values() if "url(" in v}
    for defs in root.iter(S+"defs"):
        for n in list(defs):
            if tag(n)=="linearGradient" and "url(#"+n.get("id","")+")" not in refs:defs.remove(n)
    return xml(root),{i:specs[key] for key,i in found.items()}

def restore(source,destination,cache,specs):
    """Bind each gradient to the audited native shape name, no extra objects."""
    if not specs:
        import os
        os.replace(source,destination);return 0
    names={}
    for i,spec in specs.items():
        atom=cache["atoms"][i]
        paints=atom["paintParts"]
        if atom["kind"]!="path" or len(paints)!=1 or not paints[0].get("filled") or paints[0].get("stroked"):raise ValueError("Gradient requires exactly one filled native path")
        names[f"{atom['objectName']}_PAINT_000"]=spec
    slide="ppt/slides/slide1.xml";seen=set()
    with ZipFile(source) as z:
        root=ET.fromstring(z.read(slide))
        for shape in root.iter(P+"sp"):
            name=shape.find(".//"+P+"cNvPr").get("name")
            if name not in names:continue
            if name in seen:raise ValueError("Duplicate gradient target")
            props=shape.find(P+"spPr");solid=props.find(A+"solidFill")
            if solid is None or solid.find(A+"srgbClr") is None or solid.find(A+"srgbClr").get("val","").upper()!=PLACEHOLDER[1:].upper():
                raise ValueError("Gradient placeholder was not preserved")
            index=list(props).index(solid);props.remove(solid)
            grad=ET.Element(A+"gradFill",{"rotWithShape":"1"});lst=ET.SubElement(grad,A+"gsLst")
            spec=names[name]
            for pos,rgb in spec["stops"]:
                stop=ET.SubElement(lst,A+"gs",{"pos":str(round(pos*100000))})
                color=ET.SubElement(stop,A+"srgbClr",{"val":rgb})
                ET.SubElement(color,A+"alpha",{"val":"100000"})
            ET.SubElement(grad,A+"lin",{"ang":str(spec["angle"]*60000),"scaled":"0"})
            props.insert(index,grad);seen.add(name)
        if seen!=set(names):raise ValueError("Native gradient coverage mismatch")
        with ZipFile(destination,"w") as out:
            for info in z.infolist():
                out.writestr(info,ET.tostring(root,encoding="utf-8",xml_declaration=True) if info.filename==slide else z.read(info.filename))
    return len(seen)
