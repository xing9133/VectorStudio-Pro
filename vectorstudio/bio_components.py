"""Original parametric biological components; native SVG geometry, no external artwork."""
import hashlib,json,math,re
from xml.etree import ElementTree as ET
from .svg_document import NS,xml,tag
from . import bio_cell_geometry as cell_geometry
from . import bio_pro_geometry as pro_geometry

T=lambda name:"{"+NS+"}"+name
KEY="data-vs-bio-component"
VERSION=1
DEFAULTS={
    "bilayer":{"length":240,"spacing":12,"head_radius":4,"tail_length":13,"curvature":0,"head_color":"#76B9D2","tail_color":"#315A73"},
    "receptor":{"width":42,"height":100,"color":"#7DBE9B","outline":"#355C4B"},
    "channel":{"width":54,"height":75,"pore":14,"color":"#A6A3D7","outline":"#4F497B"},
    "mitochondrion":{"width":150,"height":80,"cristae":6,"color":"#F5D5A2","membrane":"#AC6540","matrix_color":"#FBEAD0"},
    "lysosome":{"diameter":85,"cargo_count":7,"color":"#E8D3E9","outline":"#8C5A93","cargo_color":"#AF79B5"},
    "nucleus":{"width":150,"height":120,"pore_count":12,"nucleolus_ratio":.24,"color":"#DBE6F4","outline":"#58779B","nucleolus_color":"#8CA6CA"},
    "er":{"width":160,"height":105,"layers":5,"ribosomes":18,"color":"#B8DCCA","outline":"#548A76","ribosome_color":"#416E83"},
    "antibody":{"width":100,"height":100,"heavy_color":"#679BC3","light_color":"#E4AA6D","outline":"#405A76","detail":1},
    "protein_complex":{"diameter":100,"subunits":4,"color":"#7DBE9B","secondary_color":"#ADC5E3","outline":"#48645E","detail":1},
    "dna":{"length":180,"width":38,"turns":3,"base_pairs":18,"color":"#739BC6","secondary_color":"#E5A66D","outline":"#526476","detail":1},
    "rna":{"length":150,"width":36,"bases":16,"color":"#9E83B9","secondary_color":"#D4B9E8","outline":"#665179","detail":1},
    "concept":{"width":160,"height":54,"label":"Concept","color":"#E1E8EE","outline":"#62778B","text_color":"#334155"},
    "metabolite":{"width":120,"height":42,"label":"Glucose","color":"#F5E3BC","outline":"#B88C51","text_color":"#3C4654"},
    "enzyme":{"width":130,"height":58,"label":"HK2","color":"#D1E5DD","outline":"#507F6D","text_color":"#3C4654"},
    "phosphoprotein":{"width":110,"height":56,"label":"Protein","mod_count":1,"color":"#D5E3F5","outline":"#55769C","text_color":"#334155","mod_color":"#F4D58D"},
    "ubiquitin_chain":{"width":100,"height":48,"label":"Protein","mod_count":3,"color":"#D7E7DD","outline":"#58816A","text_color":"#334155","mod_color":"#DFC6E7"},
}
LABELS={"concept":"通用概念/步骤节点","bilayer":"磷脂双分子层","receptor":"跨膜受体（示意）","channel":"离子通道（示意）","mitochondrion":"线粒体","lysosome":"溶酶体","nucleus":"细胞核","er":"内质网","antibody":"抗体（IgG示意）","protein_complex":"蛋白质复合物（示意）","dna":"DNA双螺旋（示意）","rna":"RNA单链（示意）","metabolite":"代谢物节点","enzyme":"酶节点","phosphoprotein":"磷酸化蛋白（示意）","ubiquitin_chain":"泛素链（示意）"}
RANGES={"length":(40,1000),"spacing":(6,40),"head_radius":(2,12),"tail_length":(5,40),"curvature":(-120,120),"width":(20,200),"height":(30,300),"pore":(5,80),"diameter":(25,200),"nucleolus_ratio":(.12,.38)}
COUNTS={"cristae":(2,12),"cargo_count":(0,16),"pore_count":(0,24),"layers":(2,8),"ribosomes":(0,40),"detail":(0,1),"subunits":(2,8),"turns":(1,6),"base_pairs":(6,48),"bases":(6,32),"mod_count":(1,4)}
DEFAULTS.update(cell_geometry.DEFAULTS)
LABELS.update(cell_geometry.LABELS)
RANGES.update(cell_geometry.RANGES)
COUNTS.update(cell_geometry.COUNTS)
DEFAULTS.update(pro_geometry.DEFAULTS)
LABELS.update(pro_geometry.LABELS)
def validate(kind,params):
    if kind not in DEFAULTS or not isinstance(params,dict) or set(params)-set(DEFAULTS[kind]):raise ValueError("Unknown component or parameter")
    data={**DEFAULTS[kind],**params}
    for k,v in data.items():
        if k in COUNTS:
            lo,hi=COUNTS[k]
            if type(v) not in (int,float) or not math.isfinite(v) or int(v)!=v or not lo<=v<=hi:raise ValueError("Invalid "+k)
            data[k]=int(v)
        elif k in RANGES:
            lo,hi=RANGES[k]
            if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError("Invalid "+k)
            data[k]=float(v)
        elif k=="label":
            if not isinstance(v,str) or not 1<=len(v)<=32 or not re.fullmatch(r"[\w .,+()\-α-ωΑ-Ω]+",v) or not v.strip():raise ValueError("Invalid node label")
        elif not isinstance(v,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",v):raise ValueError("Invalid color "+k)
    if kind in {"bilayer","bilayer_pro"} and (data["spacing"]<2*data["head_radius"]+1 or data["length"]/data["spacing"]>150 or abs(data["curvature"])>data["length"]/3):
        raise ValueError("Incompatible bilayer spacing, head radius or curvature")
    if kind=="channel" and data["pore"]>data["width"]*.65:raise ValueError("Pore too wide")
    if kind in {"mitochondrion","mitochondrion_pro"} and (data["width"]<50 or data["height"]<40 or data["width"]/data["cristae"]<8):
        raise ValueError("Mitochondrial dimensions too small for cristae count")
    if kind=="nucleus" and min(data["width"],data["height"])<45:
        raise ValueError("Nucleus dimensions too small")
    if kind=="er" and (data["width"]<50 or data["height"]/data["layers"]<9):
        raise ValueError("ER dimensions too small for cisternae")
    if kind=="dna" and (data["base_pairs"]<data["turns"]*4 or data["length"]/data["base_pairs"]<3):
        raise ValueError("DNA length or base pair density incompatible")
    if kind=="rna" and data["length"]/data["bases"]<3:raise ValueError("RNA base density incompatible")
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
    elif kind=="channel":
        w,h,gap=p["width"],p["height"],p["pore"];a=w/2;b=h/2;r=gap/2
        for sign in (-1,1):
            add("path",d=f"M{f(sign*r)} {f(-b)} L{f(sign*a*.78)} {f(-b)} Q{f(sign*a)} {f(-b*.5)} {f(sign*a)} 0 Q{f(sign*a)} {f(b*.5)} {f(sign*a*.78)} {f(b)} L{f(sign*r)} {f(b)} Q{f(sign*r*1.3)} 0 {f(sign*r)} {f(-b)} Z",fill=p["color"],stroke=p["outline"],stroke_width=1.8)
    elif kind=="mitochondrion":
        a,b=p["width"]/2,p["height"]/2
        # Outer membrane and inner membrane are distinct editable paths.
        def bean(x,y):
            return f"M{f(-x)} 0 C{f(-x)} {f(-y*.92)} {f(-x*.45)} {f(-y*1.18)} 0 {f(-y*.72)} C{f(x*.48)} {f(-y*.42)} {f(x)} {f(-y)} {f(x)} 0 C{f(x)} {f(y)} {f(x*.45)} {f(y)} 0 {f(y*.75)} C{f(-x*.55)} {f(y*1.1)} {f(-x)} {f(y*.85)} {f(-x)} 0 Z"
        add("path",d=bean(a,b),fill=p["color"],stroke=p["membrane"],stroke_width=2)
        add("path",d=bean(a*.89,b*.76),fill=p["matrix_color"],stroke=p["membrane"],stroke_width=1.5)
        # Fold the inner membrane into alternating crista-like curves.
        for i in range(p["cristae"]):
            x=a*(-.64+1.28*i/(p["cristae"]-1));sign=-1 if i%2==0 else 1
            y=sign*b*(.38 if abs(x)>a*.45 else .48)
            dx=min(a*.12,a*.64/p["cristae"]);end=-sign*b*.20
            add("path",d=f"M{f(x-dx)} {f(y)} C{f(x-dx)} {f(end)} {f(x+dx)} {f(end)} {f(x+dx)} {f(y)}",fill="none",stroke=p["membrane"],stroke_width=2,stroke_linecap="round")
    elif kind=="lysosome":
        r=p["diameter"]/2
        add("circle",cx=0,cy=0,r=r,fill=p["color"],stroke=p["outline"],stroke_width=2)
        # Deterministic arrangement, bounded inside the lumen.
        for i in range(p["cargo_count"]):
            angle=i*2.399963229728653
            radius=r*.62*math.sqrt((i+.5)/max(1,p["cargo_count"]))
            size=r*(.085+.025*(i%3))
            add("circle",cx=radius*math.cos(angle),cy=radius*math.sin(angle),r=size,fill=p["cargo_color"],stroke=p["outline"],stroke_width=.7)
    elif kind=="nucleus":
        a,b=p["width"]/2,p["height"]/2
        add("ellipse",cx=0,cy=0,rx=a,ry=b,fill=p["color"],stroke=p["outline"],stroke_width=1.7)
        add("ellipse",cx=0,cy=0,rx=a*.91,ry=b*.91,fill="none",stroke=p["outline"],stroke_width=1.2)
        for i in range(p["pore_count"]):
            ang=2*math.pi*i/max(1,p["pore_count"])
            add("ellipse",cx=a*.955*math.cos(ang),cy=b*.955*math.sin(ang),rx=min(a,b)*.038,ry=min(a,b)*.038,fill="#FFFFFF",stroke=p["outline"],stroke_width=.85)
        r=min(a,b)*p["nucleolus_ratio"]
        add("ellipse",cx=-a*.18,cy=b*.1,rx=r*1.25,ry=r,fill=p["nucleolus_color"],stroke=p["outline"],stroke_width=1)
    elif kind=="er":
        a,b=p["width"]/2,p["height"]/2;n=p["layers"];gap=2*b/n;thick=gap*.24
        for i in range(n):
            y=-b+(i+.5)*gap;w=a*(.7+.3*math.sin(math.pi*(i+.5)/n))
            d=f"M{f(-w)} {f(y)} Q{f(-w*.48)} {f(y-gap*.28)} 0 {f(y)} Q{f(w*.48)} {f(y+gap*.28)} {f(w)} {f(y)}"
            add("path",d=d,fill="none",stroke=p["outline"],stroke_width=thick*2+2,stroke_linecap="round")
            add("path",d=d,fill="none",stroke=p["color"],stroke_width=thick*2,stroke_linecap="round")
            # Ribosome count spread across all cisternae; zero creates smooth ER schematic.
            count=p["ribosomes"]//n+int(i<p["ribosomes"]%n)
            for j in range(count):
                x=w*(-.72+1.44*(j+.5)/count)
                offset=gap*.14*math.sin(math.pi*x/w)
                add("circle",cx=x,cy=y+offset-thick-2,r=min(2.2,gap*.12),fill=p["ribosome_color"])
    elif kind=="antibody":
        a,b=p["width"]/2,p["height"]/2
        # Two heavy chains and two light chains, not atomistic geometry.
        for sign in (-1,1):
            d=f"M{f(sign*a*.13)} {f(b*.85)} L{f(sign*a*.13)} {f(b*.12)} Q{f(sign*a*.13)} 0 {f(sign*a*.3)} {f(-b*.18)} L{f(sign*a*.78)} {f(-b*.83)}"
            add("path",d=d,fill="none",stroke=p["outline"],stroke_width=a*.24+2,stroke_linecap="round",stroke_linejoin="round")
            add("path",d=d,fill="none",stroke=p["heavy_color"],stroke_width=a*.24,stroke_linecap="round",stroke_linejoin="round")
            d=f"M{f(sign*a*.55)} {f(-b*.12)} L{f(sign*a*.98)} {f(-b*.68)}"
            add("path",d=d,fill="none",stroke=p["outline"],stroke_width=a*.18+2,stroke_linecap="round")
            add("path",d=d,fill="none",stroke=p["light_color"],stroke_width=a*.18,stroke_linecap="round")
        if p["detail"]:
            for y in (b*.18,b*.3):
                add("line",x1=-a*.13,y1=y,x2=a*.13,y2=y,stroke=p["outline"],stroke_width=1.2)
            for sign in (-1,1):
                add("line",x1=sign*a*.44,y1=-b*.31,x2=sign*a*.66,y2=-b*.25,stroke=p["outline"],stroke_width=1.2)
    elif kind=="protein_complex":
        r=p["diameter"]/2;n=p["subunits"]
        part=r*(.42 if n<5 else .33);orbit=r-part
        for i in range(n):
            angle=2*math.pi*i/n-math.pi/2;x,y=orbit*math.cos(angle),orbit*math.sin(angle)
            add("ellipse",cx=x,cy=y,rx=part,ry=part*.9,fill=p["color"] if i%2==0 else p["secondary_color"],stroke=p["outline"],stroke_width=1.4,transform=f"rotate({f(i*360/n)} {f(x)} {f(y)})")
            if p["detail"]:
                add("path",d=f"M{f(x-part*.55)} {f(y-part*.12)} Q{f(x)} {f(y-part*.65)} {f(x+part*.45)} {f(y-part*.28)}",fill="none",stroke="#FFFFFF",stroke_opacity=.65,stroke_width=1.5,stroke_linecap="round")
    elif kind=="dna":
        L,a,n=p["length"],p["width"]/2,p["base_pairs"];turns=p["turns"]
        def pos(t,sign):return sign*a*math.sin(2*math.pi*turns*t)
        def curve(sign,t0,t1):
            # Cubic Hermite segments preserve smooth sinusoidal backbones.
            steps=max(1,math.ceil((t1-t0)*turns*8))
            t=t0;d=f"M{f(-L/2+L*t)} {f(pos(t,sign))}"
            for j in range(steps):
                u=t0+(t1-t0)*(j+1)/steps;dt=u-t
                y0,y1=pos(t,sign),pos(u,sign)
                dy0=sign*a*2*math.pi*turns*math.cos(2*math.pi*turns*t)
                dy1=sign*a*2*math.pi*turns*math.cos(2*math.pi*turns*u)
                d+=f" C{f(-L/2+L*(t+dt/3))} {f(y0+dy0*dt/3)} {f(-L/2+L*(u-dt/3))} {f(y1-dy1*dt/3)} {f(-L/2+L*u)} {f(y1)}";t=u
            return d
        # Alternate painter order at crossings; base pairs are schematic.
        for i in range(n):
            t=(i+.5)/n;x=-L/2+L*t;y=pos(t,1)
            add("line",x1=x,y1=-y,x2=x,y2=y,stroke=p["outline"],stroke_opacity=.6,stroke_width=1.4 if p["detail"] else 1)
        for i in range(2*turns):
            t0=i/(2*turns);t1=(i+1)/(2*turns)
            for sign in ((-1,1) if i%2==0 else (1,-1)):
                d=curve(sign,t0,t1)
                if p["detail"]:add("path",d=d,fill="none",stroke=p["outline"],stroke_width=4.8,stroke_linecap="round")
                add("path",d=d,fill="none",stroke=p["color"] if sign==1 else p["secondary_color"],stroke_width=3.2,stroke_linecap="round")
    elif kind=="rna":
        L,a,n=p["length"],p["width"]/2,p["bases"]
        points=[(-L/2+L*i/(n-1),a*.65*math.sin(i*math.pi/4)) for i in range(n)]
        d="M"+" L".join(f"{f(x)} {f(y)}" for x,y in points)
        if p["detail"]:add("path",d=d,fill="none",stroke=p["outline"],stroke_width=4.8,stroke_linecap="round",stroke_linejoin="round")
        add("path",d=d,fill="none",stroke=p["color"],stroke_width=3.2,stroke_linecap="round",stroke_linejoin="round")
        for i,(x,y) in enumerate(points):
            sign=1 if i%2==0 else -1;end=y+sign*min(a*.5,10)
            add("line",x1=x,y1=y,x2=x,y2=end,stroke=p["outline"],stroke_width=1.3)
            add("circle",cx=x,cy=end,r=2.6,fill=p["secondary_color"],stroke=p["outline"],stroke_width=.65)
    elif kind in {"concept","metabolite","enzyme","phosphoprotein","ubiquitin_chain"}:
        w,h=p["width"],p["height"];a,b=w/2,h/2
        if kind=="metabolite":
            add("rect",x=-a,y=-b,width=w,height=h,rx=min(b,12),fill=p["color"],stroke=p["outline"],stroke_width=1.5)
        else:
            add("rect",x=-a,y=-b,width=w,height=h,rx=min(b*.55,16),fill=p["color"],stroke=p["outline"],stroke_width=1.7)
        def label(text,x,y,size):
            node=add("text",x=x,y=y,font_size=size,font_family="sans-serif",text_anchor="middle",fill=p["text_color"])
            node.text=text
        # Text remains a native SVG text object; bounded label length and
        # conservative fitting, subject to publication-size review.
        size=min(16,h*.42,w*.83/(max(1,len(p["label"]))*1.02))
        if size<5:raise ValueError("Label too long for node width")
        label(p["label"],0,size*.34,size)
        if kind=="phosphoprotein":
            count=p["mod_count"];r=min(10,w/(count*3))
            for i in range(count):
                x=w*((i+.5)/count-.5)*.84
                add("line",x1=x,y1=-b,x2=x,y2=-b-r,stroke=p["outline"],stroke_width=1.5)
                add("circle",cx=x,cy=-b-r,r=r,fill=p["mod_color"],stroke=p["outline"],stroke_width=1.2)
                label("P",x,-b-r+r*.34,r*1.1)
        elif kind=="ubiquitin_chain":
            r=min(12,w*.18);x=a*.38;y=-b
            for i in range(p["mod_count"]):
                X=x+(i%2)*r*.8;Y=y-r-i*r*1.55
                add("line",x1=x if i==0 else x+((i-1)%2)*r*.8,y1=y if i==0 else y-r-(i-1)*r*1.55,x2=X,y2=Y,stroke=p["outline"],stroke_width=1.4)
                add("ellipse",cx=X,cy=Y,rx=r,ry=r*.76,fill=p["mod_color"],stroke=p["outline"],stroke_width=1.1)
                label("Ub",X,Y+r*.22,r*.8)
    elif kind in pro_geometry.DEFAULTS:
        pro_geometry.build(kind,p,g,add,f,native)
    elif kind in cell_geometry.DEFAULTS:
        cell_geometry.build(kind,p,g,add,f,native)
    return p,g

def fingerprint(group):
    # Ignore editor-assigned child IDs so copy/paste does not stale a component.
    from copy import deepcopy
    clone=ET.Element(T("g"))
    for child in group:clone.append(deepcopy(child))
    # Canonicalize only component-local gradient references. Legacy components
    # without paint servers retain exactly their old fingerprint.
    paints={n.get("id"):"paint-"+str(i) for i,n in enumerate(n for n in clone.iter() if tag(n) in {"linearGradient","radialGradient"})}
    for n in clone.iter():
        n.attrib.pop("id",None)
        for k in ("fill","stroke"):
            m=re.fullmatch(r"url\(#([^()]+)\)",n.get(k,""))
            if m and m[1] in paints:n.set(k,"url(#"+paints[m[1]]+")")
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
    paint_ids={}
    for node in generated:
        for part in node.iter():
            if tag(part) in {"defs","stop"}:continue
            while True:
                serial+=1;key=group.get("id")+"-part-"+str(serial)
                if key not in used:break
            if tag(part) in {"linearGradient","radialGradient"}:
                paint_ids[part.get("id")]=key
            used.add(key);part.set("id",key)
        group.append(node)
    for node in group.iter():
        for k in ("fill","stroke"):
            m=re.fullmatch(r"url\(#([^()]+)\)",node.get(k,""))
            if m and m[1] in paint_ids:node.set(k,"url(#"+paint_ids[m[1]]+")")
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
