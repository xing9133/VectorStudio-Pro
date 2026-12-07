"""Conservative native polygon clip materialization for the PPTX export copy.

Only explicit, opaque, solid closed path/rectangle leaves and neutral groups.
Preserve transforms and painter order. No raster fallback, source changes or
approximate curve flattening. Require exact renders at native and double scale.
"""
from copy import deepcopy
import math,re
from xml.etree import ElementTree as ET
import pathops
from .svg_document import NS,tag,xml,render,matrix,multiply,inverse,IDENT
from .path_nodes import parse_path
from .cell_engine import safe_svg

S="{"+NS+"}"
REF=re.compile(r"url\(#([\w.-]+)\)")
PAINT=re.compile(r"#[0-9a-fA-F]{6}|black|white")
def path(node,transform=IDENT,*,curves=True):
    p=pathops.Path()
    p.fillType=pathops.FillType.EVEN_ODD if node.get("fill-rule","nonzero")=="evenodd" else pathops.FillType.WINDING
    if tag(node)=="rect":
        x,y,w,h=(float(node.get(k,"0")) for k in ("x","y","width","height"))
        if min(w,h)<=0 or node.get("rx") or node.get("ry"):raise ValueError("Unsupported rounded/empty rectangle")
        commands=[("M",[x,y]),("L",[x+w,y]),("L",[x+w,y+h]),("L",[x,y+h]),("Z",[])]
    elif tag(node)=="path":commands=parse_path(node.get("d",""))
    else:raise ValueError("Clip materialization needs closed polygon paths or rectangles")
    if len(commands)>60000:raise ValueError("Path budget exceeded")
    a,b,c,d,e,f=transform
    opened=False;count=0
    for k,values in commands:
        if k=="Z":
            if not opened:raise ValueError("Invalid closed polygon")
            p.close();opened=False;continue
        if k not in (("M","L","Q","C") if curves else ("M","L")) or k=="M" and opened or k!="M" and not opened:raise ValueError("Only explicitly closed supported paths")
        coords=[]
        for x,y in zip(values[::2],values[1::2]):
            u,v=a*x+c*y+e,b*x+d*y+f
            if not all(math.isfinite(z) and abs(z)<=100000 for z in (u,v)):raise ValueError("Coordinate budget exceeded")
            coords.extend((u,v))
        {"M":p.moveTo,"L":p.lineTo,"Q":p.quadTo,"C":p.cubicTo}[k](*coords);opened=True;count+=len(coords)//2
    if opened or not count:raise ValueError("Open or empty polygon")
    return p,count

def outline_line(node):
    # Only axis-aligned, solid, opaque, butt-cap strokes can be represented
    # by an exact rectangle here. Keep arbitrary strokes unsupported.
    allowed={"id","transform","clip-path","fill","fill-rule","fill-opacity","stroke","stroke-width","stroke-opacity","opacity","stroke-linecap","x1","y1","x2","y2"}
    if set(node.attrib)-allowed-{k for k in node.attrib if k.startswith("data-")} or len(node):
        raise ValueError("Unsupported clipped line attributes")
    if node.get("fill","none")!="none" or not PAINT.fullmatch(node.get("stroke","none")) or node.get("stroke-linecap","butt")!="butt" or float(node.get("opacity","1"))!=1 or float(node.get("stroke-opacity","1"))!=1:
        raise ValueError("Only opaque solid butt-cap lines supported")
    x,y,X,Y=(float(node.get(k,"0")) for k in ("x1","y1","x2","y2"))
    w=float(node.get("stroke-width","1"))
    if not all(math.isfinite(v) for v in (x,y,X,Y,w)) or w<=0 or (x,y)==(X,Y) or (x!=X and y!=Y):
        raise ValueError("Only nonempty axis-aligned lines supported")
    l,t,r,b=(x-w/2,min(y,Y),x+w/2,max(y,Y)) if x==X else (min(x,X),y-w/2,max(x,X),y+w/2)
    attrs={k:v for k,v in node.attrib.items() if k in {"id","transform","clip-path"} or k.startswith("data-")}
    attrs.update(x=str(l),y=str(t),width=str(r-l),height=str(b-t),fill=node.get("stroke"),stroke="none")
    return ET.Element(S+"rect",attrs)

def native_data(shape):
    parts=[];count=0
    for verb,points in shape:
        if verb==pathops.PathVerb.CLOSE:parts.append("Z");continue
        name={pathops.PathVerb.MOVE:"M",pathops.PathVerb.LINE:"L",pathops.PathVerb.QUAD:"Q",pathops.PathVerb.CUBIC:"C"}.get(verb)
        if name is None:raise ValueError("Unsupported result curve")
        parts.append(name+" "+" ".join(format(v,".10g") for pt in points for v in pt));count+=len(points)
    return " ".join(parts),count

def materialize(source):
    safe_svg(source);data=source.read_bytes();root=ET.fromstring(data)
    if not any(n.get("clip-path") for n in root.iter()):return data,{"materialized":False}
    if set(root.attrib)-{"id","width","height","viewBox","version"}:raise ValueError("Unsupported root presentation")
    x,y,w,h=map(float,root.get("viewBox","").replace(","," ").split())
    W,H=float(root.get("width",w)),float(root.get("height",h))
    if not all(math.isfinite(v) for v in (x,y,w,h,W,H)) or min(w,h,W,H)<=0 or W*H>4_000_000 or not math.isclose(W/H,w/h,rel_tol=1e-6):
        raise ValueError("Clip verification needs bounded matching viewport (native <=4 MP)")
    ids={};clips={};gradients={}
    for n in root.iter():
        key=n.get("id")
        if key:
            if key in ids:raise ValueError("Duplicate SVG ID")
            ids[key]=n
        if tag(n)=="linearGradient" and key:gradients[key]=n
        if tag(n)=="clipPath":
            if not key or set(n.attrib)-{"id","clipPathUnits"} or n.get("clipPathUnits","userSpaceOnUse")!="userSpaceOnUse" or len(n)!=1:raise ValueError("Unsupported clip definition")
            child=n[0];allowed={"id","d"} if tag(child)=="path" else {"id","x","y","width","height"}
            if len(child) or set(child.attrib)-allowed:raise ValueError("Unsupported clip geometry")
            clips[key]=child
    # Do not change paths that can be referenced by other objects.
    if any(n.get("href") or n.get("{http://www.w3.org/1999/xlink}href") for n in root.iter()):raise ValueError("Referenced geometry unsupported")
    out=deepcopy(root);budget=0;changed=removed=outlined=0;mask_cache={};gradient_specs={};new_gradients=[]
    def geometry(node,m,*,curves=True):
        nonlocal budget
        p,count=path(node,m,curves=curves);budget+=count
        if budget>500000:raise ValueError("Total clip vertex budget exceeded")
        return p
    def visit(parent,world=IDENT,active=(),neutral=True,depth=0):
        nonlocal changed,removed,budget,outlined
        if depth>32:raise ValueError("Nested clip depth exceeded")
        for n in list(parent):
            kind=tag(n)
            if kind in ("defs","title","desc"):continue
            if kind not in ("g","path","rect","circle","ellipse","line","polyline","polygon","text"):raise ValueError("Unsupported clip document element")
            m=multiply(world,matrix(n.get("transform")))
            c=n.get("clip-path")
            inherited=active
            if c:
                match=REF.fullmatch(c)
                if not match or match[1] not in clips:raise ValueError("Unresolved clip")
                inherited=active+((clips[match[1]],m),)
            metadata={k for k in n.attrib if k.startswith("data-")}
            if kind=="g":
                simple=neutral and not(set(n.attrib)-{"id","transform","clip-path"}-metadata)
                if inherited and not simple:raise ValueError("Inherited paint or group opacity not supported")
                visit(n,m,inherited,simple,depth+1)
                n.attrib.pop("clip-path",None)
                continue
            if not inherited:continue
            if kind=="line":
                if not neutral:raise ValueError("Inherited line paint unsupported")
                rect=outline_line(n);i=list(parent).index(n);parent.remove(n);parent.insert(i,rect)
                n=rect;kind="rect";outlined+=1
            allowed={"id","transform","clip-path","fill","fill-rule","fill-opacity","stroke","stroke-width","stroke-opacity","opacity"}|({"d"} if kind=="path" else {"x","y","width","height"} if kind=="rect" else set())
            fill=n.get("fill","black");ref=REF.fullmatch(fill);gradient=gradients.get(ref[1]) if ref else None
            if not neutral or len(n) or set(n.attrib)-allowed-metadata or not (PAINT.fullmatch(fill) or gradient is not None) or n.get("stroke","none")!="none" or float(n.get("opacity","1"))!=1 or float(n.get("fill-opacity","1"))!=1 or n.get("fill-rule","nonzero") not in ("nonzero","evenodd"):
                raise ValueError("Clip contains non-flat or unsupported paint")
            # Intersect in the leaf's own coordinate system. Parent transforms
            # remain intact in the export copy.
            shape=geometry(n,IDENT);inv=inverse(m);original_bounds=shape.bounds
            if gradient is not None and any(verb not in (pathops.PathVerb.MOVE,pathops.PathVerb.LINE,pathops.PathVerb.CLOSE) for verb,_ in shape):raise ValueError("Gradient requires straight-edged geometry")
            for clip,clip_world in inherited:
                coords=multiply(inv,clip_world);cache_key=(id(clip),coords)
                if cache_key not in mask_cache:
                    mask_cache[cache_key]=geometry(clip,coords,curves=False)
                shape=pathops.op(shape,mask_cache[cache_key],pathops.PathOp.INTERSECTION)
            commands,count=native_data(shape);budget+=count
            if budget>500000 or count>60000:raise ValueError("Resulting path exceeds vertex budget")
            if not count:parent.remove(n);removed+=1;continue
            if shape.fillType!=pathops.FillType.WINDING:raise ValueError("Nonzero winding required for native PPTX")
            attrs={k:v for k,v in n.attrib.items() if k not in {"clip-path","d","x","y","width","height","fill-rule"}}
            attrs.update(d=commands,fill=attrs.get("fill","black"),**{"fill-rule":"nonzero"})
            if gradient is not None:
                from .pptx_gradient import gradient_definition
                key=n.get("id")
                if not key:raise ValueError("Gradient geometry needs an ID")
                serial=len(new_gradients)+1;gid=f"vs-export-gradient-{serial}"
                while gid in ids:serial+=1;gid=f"vs-export-gradient-{serial}"
                ids[gid]=True
                fixed,spec=gradient_definition(gradient,original_bounds,shape.bounds,gid,m)
                spec["gradient_id"]=gid;gradient_specs[key]=spec;new_gradients.append(fixed);attrs["fill"]="url(#"+gid+")"
            i=list(parent).index(n);parent.remove(n);parent.insert(i,ET.Element(S+"path",attrs));changed+=1
    visit(out)
    for defs in list(out.iter(S+"defs")):
        for n in list(defs):
            if tag(n)=="clipPath":defs.remove(n)
    if new_gradients:
        defs=ET.Element(S+"defs");defs.extend(new_gradients);out.insert(0,defs)
    if any(n.get("clip-path") for n in out.iter()):raise ValueError("Residual clip")
    # Verify original and normalized geometry on transparent RGBA, not
    # white-composited pixels. Exact raster equality is a necessary gate.
    for scale in (1,2):
        a,b=deepcopy(root),deepcopy(out)
        for n in (a,b):
            n.set("width",str(W*scale));n.set("height",str(H*scale))
        if render(a).tobytes()!=render(b).tobytes():raise ValueError("Clip conversion changes rendered pixels")
    return xml(out),{"materialized":True,"changed_shapes":changed,"fully_clipped_shapes":removed,"outlined_lines":outlined,"pixel_exact_scales":[1,2],"native_only":True,"gradient_specs":gradient_specs}
