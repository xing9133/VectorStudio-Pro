"""Conservative editable DrawingML freeform and group adapter (no tracing)."""
import math,re
from xml.etree import ElementTree as ET
A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
P="{http://schemas.openxmlformats.org/presentationml/2006/main}"
NS="http://www.w3.org/2000/svg"
T=lambda name:"{"+NS+"}"+name
EMU=9525
ET.register_namespace("",NS)

def num(v):
    if not math.isfinite(v) or abs(v)>1e8:raise ValueError("Geometry exceeds bound")
    return format(v,".10g")

def pair(node,tag,keys):
    child=node.find(A+tag)
    if child is None:raise ValueError("Missing DrawingML "+tag)
    values=tuple(int(child.get(k))/EMU for k in keys)
    for value in values:num(value)
    return values

def transform(node,group=False):
    if node is None or set(node.attrib)-{"rot","flipH","flipV"}:raise ValueError("Unsupported transform")
    x,y=pair(node,"off",("x","y")) if node.find(A+"off") is not None else (0.,0.)
    w,h=pair(node,"ext",("cx","cy"))
    if min(w,h)<0 or (group and min(w,h)<=0):raise ValueError("Invalid extent")
    rot=int(node.get("rot","0"))/60000
    if abs(rot)>360:raise ValueError("Unsupported rotation")
    flags=[node.get(k,"0") for k in ("flipH","flipV")]
    if any(v not in {"0","1","true","false"} for v in flags):raise ValueError("Invalid flip")
    fx,fy=(-1 if v in {"1","true"} else 1 for v in flags)
    cx,cy=w/2,h/2
    value=f"translate({num(x+cx)} {num(y+cy)}) rotate({num(rot)}) scale({fx} {fy}) translate({num(-cx)} {num(-cy)})"
    if group:
        u,v=pair(node,"chOff",("x","y"));cw,ch=pair(node,"chExt",("cx","cy"))
        if min(cw,ch)<=0:raise ValueError("Invalid group extent")
        value+=f" scale({num(w/cw)} {num(h/ch)}) translate({num(-u)} {num(-v)})"
    a=math.radians(rot);bw=abs(w*math.cos(a))+abs(h*math.sin(a));bh=abs(w*math.sin(a))+abs(h*math.cos(a))
    return value,w,h,(x+cx-bw/2,y+cy-bh/2,bw,bh)

def color(node):
    if node.find(A+"noFill") is not None:return "none"
    solid=node.find(A+"solidFill")
    if solid is None or len(solid)!=1:raise ValueError("Explicit RGB fill required")
    rgb=solid[0]
    if rgb.tag!=A+"srgbClr" or len(rgb) or not re.fullmatch(r"[0-9a-fA-F]{6}",rgb.get("val","")):raise ValueError("Unsupported theme/color effect")
    return "#"+rgb.get("val")

def paint(props,kind):
    attrs={"fill":"none" if kind=="line" else color(props)}
    ln=props.find(A+"ln")
    if ln is None or set(ln.attrib)-{"w","cap"}:raise ValueError("Explicit supported stroke required")
    attrs["stroke"]=color(ln);width=int(ln.get("w","9525"))/EMU
    if not 0<=width<=100:raise ValueError("Unsupported stroke width")
    attrs["stroke-width"]=num(width)
    cap={"flat":"butt","rnd":"round","sq":"square"}.get(ln.get("cap","flat"))
    if cap is None:raise ValueError("Unsupported line cap")
    attrs["stroke-linecap"]=cap
    attrs["stroke-linejoin"]="miter"
    for n in ln:
        if n.tag==A+"round":attrs["stroke-linejoin"]="round"
        elif n.tag==A+"bevel":attrs["stroke-linejoin"]="bevel"
        elif n.tag==A+"miter":
            limit=int(n.get("lim","800000"))/100000
            if not 1<=limit<=100:raise ValueError("Unsupported miter limit")
            attrs["stroke-miterlimit"]=num(limit)
        elif n.tag not in {A+"solidFill",A+"noFill"}:raise ValueError("Unsupported stroke feature")
    return attrs

def path_data(path,w,h):
    if set(path.attrib)-{"w","h","fill","stroke","extrusionOk"}:raise ValueError("Unsupported freeform path attributes")
    pw,ph=int(path.get("w","0")),int(path.get("h","0"))
    if min(pw,ph)<=0:raise ValueError("Explicit freeform dimensions required")
    if len(path)>20000:raise ValueError("Too many path commands")
    commands={A+"moveTo":("M",1),A+"lnTo":("L",1),A+"cubicBezTo":("C",3),A+"quadBezTo":("Q",2),A+"close":("Z",0)}
    parts=[]
    for command in path:
        if command.tag not in commands:raise ValueError("Unsupported freeform command")
        letter,count=commands[command.tag]
        if len(command)!=count or any(p.tag!=A+"pt" for p in command):raise ValueError("Invalid freeform points")
        points=[num(int(p.get(k))*scale) for p in command for k,scale in (("x",w/pw),("y",h/ph))]
        parts.append(" ".join([letter,*points]))
    if not parts or not parts[0].startswith("M "):raise ValueError("Freeform must start with moveTo")
    return " ".join(parts)

def convert(node,depth=0):
    if depth>24:raise ValueError("Group nesting exceeds limit")
    if node.tag==P+"grpSp":
        props=node.find(P+"grpSpPr")
        if props is None or any(n.tag!=A+"xfrm" for n in props):raise ValueError("Unsupported group properties")
        m,w,h,bounds=transform(props.find(A+"xfrm"),True)
        out=ET.Element(T("g"),{"transform":m})
        for child in node:
            if child.tag in {P+"nvGrpSpPr",P+"grpSpPr"}:continue
            result,_=convert(child,depth+1);out.append(result)
        if not len(out):raise ValueError("Empty group")
        return out,bounds
    if node.tag not in {P+"sp",P+"cxnSp"}:raise ValueError("Unsupported member of group")
    props=node.find(P+"spPr")
    if props is None or any(n.tag not in {A+x for x in ("xfrm","custGeom","prstGeom","solidFill","noFill","ln")} for n in props):raise ValueError("Unsupported shape effect/fill")
    if any((t.text or "").strip() for t in node.iter(A+"t")):raise ValueError("Native text layout requires review")
    style=node.find(P+"style")
    if style is not None and any(n.tag==A+"effectRef" and n.get("idx","0")!="0" for n in style):raise ValueError("Theme effect unsupported")
    m,w,h,bounds=transform(props.find(A+"xfrm"));out=ET.Element(T("g"),{"transform":m})
    preset=props.find(A+"prstGeom");custom=props.find(A+"custGeom")
    if (preset is None)==(custom is None):raise ValueError("Exactly one geometry required")
    kind=preset.get("prst") if preset is not None else "custom";attrs=paint(props,kind)
    if custom is not None:
        paths=custom.find(A+"pathLst")
        if paths is None or not 1<=len(paths)<=64:raise ValueError("Invalid freeform path list")
        for p in paths:
            if p.tag!=A+"path":raise ValueError("Unsupported freeform")
            a=dict(attrs)
            if p.get("fill","norm")=="none":a["fill"]="none"
            elif p.get("fill","norm")!="norm":raise ValueError("Unsupported path fill modifier")
            if p.get("stroke","1") in {"0","false"}:a["stroke"]="none"
            elif p.get("stroke","1") not in {"1","true"}:raise ValueError("Unsupported path stroke")
            ET.SubElement(out,T("path"),{**a,"d":path_data(p,w,h)})
    else:
        av=preset.find(A+"avLst")
        if av is not None and len(av):raise ValueError("Adjusted preset unsupported")
        if kind=="rect":ET.SubElement(out,T("rect"),{**attrs,"width":num(w),"height":num(h)})
        elif kind=="ellipse":ET.SubElement(out,T("ellipse"),{**attrs,"cx":num(w/2),"cy":num(h/2),"rx":num(w/2),"ry":num(h/2)})
        elif kind=="line":ET.SubElement(out,T("line"),{**attrs,"x1":"0","y1":"0","x2":num(w),"y2":num(h)})
        elif kind=="diamond":ET.SubElement(out,T("polygon"),{**attrs,"points":f"{num(w/2)},0 {num(w)},{num(h/2)} {num(w/2)},{num(h)} 0,{num(h/2)}"})
        else:raise ValueError("Unsupported native preset: "+str(kind))
    return out,bounds

def group_svg(node):
    if sum(1 for _ in node.iter(P+"sp"))>1200:raise ValueError("Too many native members")
    content,(x,y,w,h)=convert(node)
    # Pad the original bounding box for strokes; native viewport is kept in
    # slide coordinates, so no geometry flattening or approximation is needed.
    pad=max(4.,max(w,h)*.04);w+=2*pad;h+=2*pad;x-=pad;y-=pad
    if max(w,h)>32000 or max(w,h)/min(w,h)>100:raise ValueError("Unsupported group canvas")
    root=ET.Element(T("svg"),{"width":num(w),"height":num(h),"viewBox":" ".join(map(num,(x,y,w,h)))})
    root.append(content)
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)
