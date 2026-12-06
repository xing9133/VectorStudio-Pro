"""Original parametric biological components; native SVG geometry, no external artwork."""
import hashlib,json,math,re
from xml.etree import ElementTree as ET
from .svg_document import NS,xml,tag

T=lambda name:"{"+NS+"}"+name
KEY="data-vs-bio-component"
VERSION=1
DEFAULTS={
    "bilayer":{"length":240,"spacing":12,"head_radius":4,"tail_length":13,"curvature":0,"head_color":"#76B9D2","tail_color":"#315A73"},
    "receptor":{"width":42,"height":100,"color":"#7DBE9B","outline":"#355C4B"},
    "channel":{"width":54,"height":75,"pore":14,"color":"#A6A3D7","outline":"#4F497B"},
}
LABELS={"bilayer":"磷脂双分子层","receptor":"跨膜受体（示意）","channel":"离子通道（示意）"}
RANGES={"length":(40,1000),"spacing":(6,40),"head_radius":(2,12),"tail_length":(5,40),"curvature":(-120,120),"width":(20,200),"height":(30,300),"pore":(5,80)}
def validate(kind,params):
    if kind not in DEFAULTS or not isinstance(params,dict) or set(params)-set(DEFAULTS[kind]):raise ValueError("Unknown component or parameter")
    data={**DEFAULTS[kind],**params}
    for k,v in data.items():
        if k in RANGES:
            lo,hi=RANGES[k]
            if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError("Invalid "+k)
            data[k]=float(v)
        elif not isinstance(v,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",v):raise ValueError("Invalid color "+k)
    if kind=="bilayer" and (data["spacing"]<2*data["head_radius"]+1 or data["length"]/data["spacing"]>150 or abs(data["curvature"])>data["length"]/3):
        raise ValueError("Incompatible bilayer spacing, head radius or curvature")
    if kind=="channel" and data["pore"]>data["width"]*.65:raise ValueError("Pore too wide")
    return data

def f(v):return format(v,".9g")
def native(kind,params):
    p=validate(kind,params);g=ET.Element(T("g"))
    def add(name,**attrs):
        return ET.SubElement(g,T(name),{k.replace("_","-"):f(v) if isinstance(v,(float,int)) else v for k,v in attrs.items()})
    if kind=="bilayer":
        L,s,r,t,c=(p[k] for k in ("length","spacing","head_radius","tail_length","curvature"))
        n=max(2,int(L/s)+1)
        gap=t+r+1
        for i in range(n):
            x=-L/2+i*L/(n-1);u=2*x/L;y=c*u*u
            slope=4*c*u/L;norm=math.hypot(1,slope);nx,ny=-slope/norm,1/norm;tx,ty=1/norm,slope/norm
            for sign in (-1,1):
                hx,hy=x+sign*gap*nx,y+sign*gap*ny
                for side in (-1,1):
                    ax,ay=hx+side*r*.38*tx-sign*r*.8*nx,hy+side*r*.38*ty-sign*r*.8*ny
                    bx,by=ax-sign*t*.55*nx+side*r*.32*tx,ay-sign*t*.55*ny+side*r*.32*ty
                    ex,ey=ax-sign*t*nx+side*r*.15*tx,ay-sign*t*ny+side*r*.15*ty
                    add("path",d=f"M{f(ax)} {f(ay)} L{f(bx)} {f(by)} L{f(ex)} {f(ey)}",fill="none",stroke=p["tail_color"],stroke_width=1.5,stroke_linecap="round",stroke_linejoin="round")
                add("circle",cx=hx,cy=hy,r=r,fill=p["head_color"],stroke=p["tail_color"],stroke_width=.8)
    elif kind=="receptor":
        w,h=p["width"],p["height"];a=w/2;b=h/2
        add("path",d=f"M{f(-a*.38)} {f(b)} Q{f(-a)} {f(b*.68)} {f(-a*.45)} 0 L{f(-a*.45)} {f(-b*.25)} Q{f(-a*1.2)} {f(-b*.55)} {f(-a*.7)} {f(-b*.85)} Q0 {f(-b*1.15)} {f(a*.7)} {f(-b*.85)} Q{f(a*1.2)} {f(-b*.55)} {f(a*.45)} {f(-b*.25)} L{f(a*.45)} 0 Q{f(a)} {f(b*.68)} {f(a*.38)} {f(b)} Z",fill=p["color"],stroke=p["outline"],stroke_width=1.8)
    else:
        w,h,gap=p["width"],p["height"],p["pore"];a=w/2;b=h/2;r=gap/2
        for sign in (-1,1):
            add("path",d=f"M{f(sign*r)} {f(-b)} L{f(sign*a*.78)} {f(-b)} Q{f(sign*a)} {f(-b*.5)} {f(sign*a)} 0 Q{f(sign*a)} {f(b*.5)} {f(sign*a*.78)} {f(b)} L{f(sign*r)} {f(b)} Q{f(sign*r*1.3)} 0 {f(sign*r)} {f(-b)} Z",fill=p["color"],stroke=p["outline"],stroke_width=1.8)
    return p,g

def fingerprint(group):
    # Ignore editor-assigned child IDs so copy/paste does not stale a component.
    from copy import deepcopy
    clone=ET.Element(T("g"))
    for child in group:
        node=deepcopy(child)
        for n in node.iter():n.attrib.pop("id",None)
        clone.append(node)
    return hashlib.sha256(xml(clone)).hexdigest()

def describe(group):
    raw=group.get(KEY,"")
    if tag(group)!="g" or not raw or len(raw)>4096:raise ValueError("Not a supported biological component")
    info=json.loads(raw)
    if not isinstance(info,dict) or set(info)!={"version","kind","params","fingerprint"} or info["version"]!=VERSION:raise ValueError("Unsupported component schema")
    p=validate(info["kind"],info["params"])
    if fingerprint(group)!=info["fingerprint"]:raise ValueError("Component children were edited; retain manual geometry or create a new component")
    _,expected=native(info["kind"],p)
    if fingerprint(expected)!=info["fingerprint"]:raise ValueError("Component geometry and parameters differ")
    return info["kind"],p

def populate(group,kind,params,occupied):
    p,generated=native(kind,params)
    for child in list(group):group.remove(child)
    used=set(occupied);serial=0
    for node in generated:
        while True:
            serial+=1;key=group.get("id")+"-part-"+str(serial)
            if key not in used:break
        used.add(key);node.set("id",key);group.append(node)
    group.set(KEY,json.dumps({"version":VERSION,"kind":kind,"params":p,"fingerprint":fingerprint(group)},ensure_ascii=True,sort_keys=True,separators=(",",":")))

def insert(doc,kind,params,center):
    vx,vy,w,h=doc.viewbox
    x,y=center
    if not all(math.isfinite(v) for v in (x,y)) or not(vx<=x<=vx+w and vy<=y<=vy+h):raise ValueError("Component center outside canvas")
    if doc.root.get("data-vs-locked")=="1" or any(doc.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):raise ValueError("Unsupported or locked root")
    occupied={n.get("id") for n in doc.root.iter()}
    i=1
    while f"vs-bio-{i}" in occupied:i+=1
    key=f"vs-bio-{i}"
    group=ET.Element(T("g"),{"id":key,"transform":f"translate({f(x)} {f(y)})"})
    populate(group,kind,params,occupied)
    doc.change(lambda:doc.root.append(group))
    return key

def edit(doc,key,params):
    doc.require_editable(key);group=doc.nodes[key];kind,old=describe(group)
    old.update(params)
    # Refuse external references to regenerated child IDs.
    children=set(group.iter())-{group}
    ids={n.get("id") for n in children if n.get("id")}
    for node in doc.root.iter():
        if node in children:continue
        for attr,value in node.attrib.items():
            if attr=="id" or attr==KEY:continue
            if any(re.search(r"#"+re.escape(i)+r"(?![A-Za-z0-9_.:-])",value) for i in ids):
                raise ValueError("Component child is externally referenced")
    occupied={n.get("id") for n in doc.root.iter() if n not in children}
    doc.change(lambda:populate(group,kind,old,occupied))
    return key
