"""Conservative self-contained vector asset subset, no external resources."""
import hashlib,math,re
from copy import deepcopy
from xml.etree import ElementTree as ET
from .svg_document import NS,OBJECTS,xml,tag,render,matrix
from .asset_css import flatten

MAX_ASSET=2*1024*1024
T=lambda s:"{"+NS+"}"+s
ID=re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]{0,127}\Z")
NUM=r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
REF=re.compile(r"url\(\s*#([A-Za-z_][A-Za-z0-9_.:-]{0,127})\s*\)\Z")
QUOTED_REF=re.compile(r"""url\(\s*(['"])#([A-Za-z0-9_.:-]{1,256})\1\s*\)\Z""")
INPUT_ID=re.compile(r"[A-Za-z0-9_.:-]{1,256}\Z")
INPUT_REF=re.compile(r"url\(\s*#([A-Za-z0-9_.:-]{1,256})\s*\)\Z")
PAINT={"fill","stroke","fill-opacity","stroke-opacity","stroke-width","stroke-linecap","stroke-linejoin","stroke-miterlimit","stroke-dasharray","stroke-dashoffset","fill-rule","clip-rule","opacity","display","visibility","color","font-family","font-size","font-weight","font-style","text-anchor","dominant-baseline","letter-spacing","word-spacing","stop-color","stop-opacity","clip-path","paint-order","line-height","font-variant","font-stretch","text-decoration"}
GEOM={"d","x","y","x1","y1","x2","y2","width","height","rx","ry","cx","cy","r","fx","fy","fr","points","dx","dy","rotate","textLength","lengthAdjust","gradientUnits","gradientTransform","spreadMethod","offset","clipPathUnits","transform"}
SHAPES=OBJECTS-{"use"}
DEFS={"defs","linearGradient","radialGradient","clipPath","stop"}
ALLOWED=SHAPES|DEFS|{"svg","tspan","use"}
SPACE="{http://www.w3.org/XML/1998/namespace}space"
ROOT_ATTR=PAINT|{"viewBox","width","height","version","preserveAspectRatio","id",SPACE,"x","y"}
# Only these exact legacy SVG DTD names/locations may be removed. Never
# resolve an external DTD, allow internal subsets, or expand entities.
STANDARD_DTD=re.compile(r"""<!DOCTYPE\s+svg\s+PUBLIC\s+(?:"-//W3C//DTD SVG 1\.1//EN"|'-//W3C//DTD SVG 1\.1//EN')\s+(?:"https?://www\.w3\.org/Graphics/SVG/1\.1/DTD/svg11\.dtd"|'https?://www\.w3\.org/Graphics/SVG/1\.1/DTD/svg11\.dtd')\s*>""")
# Other standard SVG 1.0/1.1 DTD declarations; remove only exact W3C
# pairs, with no internal subset or external resource resolution.
LEGACY_DTD=re.compile(r"""<!DOCTYPE\s+svg\s+PUBLIC\s+(['"])-//W3C//DTD SVG (?P<v>1\.0|1\.1 Basic|1\.1 Tiny)//EN\1\s+(['"])https?://www\.w3\.org/Graphics/SVG/(?P<path>1\.0/DTD/svg10\.dtd|1\.1/DTD/svg11-basic\.dtd|1\.1/DTD/svg11-tiny\.dtd)\3\s*>""")
def remove_legacy_dtd(raw):
    pairs={"1.0":"1.0/DTD/svg10.dtd","1.1 Basic":"1.1/DTD/svg11-basic.dtd","1.1 Tiny":"1.1/DTD/svg11-tiny.dtd"}
    return LEGACY_DTD.sub(lambda m:"" if pairs[m["v"]]==m["path"] else m[0],raw,count=1)

def digest(data):return hashlib.sha256(data).hexdigest()
def scalar(raw):
    if raw is None:return None
    m=re.fullmatch(r"("+NUM+r")(px|pt|pc|mm|cm|in)?",raw.strip())
    if not m:raise ValueError("Unsupported absolute SVG length")
    val=float(m[1])*{None:1,"px":1,"pt":96/72,"pc":16,"mm":96/25.4,"cm":96/2.54,"in":96}[m[2]]
    if not math.isfinite(val) or not 0<val<=32000:raise ValueError("Invalid viewport")
    return val

HREFS={"href","{http://www.w3.org/1999/xlink}href"}
GRADIENTS={"linearGradient","radialGradient"}

def local_links(root):
    """Materialize a bounded subset of local references as editable geometry."""
    nodes=list(root.iter())
    by_id={n.get("id"):n for n in nodes if n.get("id")}
    parents={child:parent for parent in nodes for child in parent}
    links={}
    for node in nodes:
        keys=HREFS.intersection(node.attrib)
        if not keys:
            if tag(node)=="use":raise ValueError("Missing use target")
            continue
        if len(keys)!=1:raise ValueError("Ambiguous local reference")
        key=next(iter(keys));value=node.get(key)
        if not value.startswith("#") or not ID.fullmatch(value[1:]):raise ValueError("Unsafe local reference")
        target=by_id.get(value[1:])
        if target is None:raise ValueError("Missing local target")
        if tag(node) in GRADIENTS:
            if tag(target)!=tag(node) or tag(parents.get(target,root))!="defs" or tag(parents.get(node,root))!="defs":
                raise ValueError("Unsupported gradient reference")
        elif tag(node)=="use":
            # Only simple leaf geometry directly under defs, never symbols,
            # nested uses, text, groups, or targets outside the asset.
            if tag(target) not in {"path","rect","circle","ellipse","line","polygon","polyline"} or len(target) or tag(parents.get(target,root))!="defs":
                raise ValueError("Unsupported use target")
            ancestor=parents.get(node)
            while ancestor is not None:
                if tag(ancestor) in DEFS:raise ValueError("Use inside definitions unsupported")
                ancestor=parents.get(ancestor)
            if len(node):raise ValueError("Use children unsupported")
            if set(node.attrib)-PAINT-{"id","x","y","transform",key}:raise ValueError("Unsupported use geometry")
            for axis in ("x","y"):
                if not re.fullmatch(NUM,node.get(axis,"0")) or not math.isfinite(float(node.get(axis,"0"))):
                    raise ValueError("Unsupported use offset")
        else:raise ValueError("Unsupported local reference type")
        links[node]=(key,target)
    if not links:return None
    if len(links)>128:raise ValueError("Too many local references")
    # Bound expansion before cloning and reject loops before any render.
    for node in links:
        seen={node};target=links[node][1]
        while target in links:
            if target in seen or len(seen)>=16:raise ValueError("Cyclic or excessive local reference chain")
            seen.add(target);target=links[target][1]
    if len(nodes)+len(links)*2>5000:raise ValueError("Local reference expansion exceeds limit")
    original=deepcopy(root)
    done=set()
    def gradient(node):
        if node in done:return
        key,target=links[node]
        if target in links:gradient(target)
        for k,v in target.attrib.items():
            if k!="id" and k not in HREFS and k not in node.attrib:node.set(k,v)
        if not len(node):
            if len(target)>128:raise ValueError("Too many inherited gradient stops")
            for stop in target:
                if tag(stop)!="stop" or len(stop):raise ValueError("Unsupported linked gradient children")
                clone=deepcopy(stop);clone.attrib.pop("id",None);node.append(clone)
        node.attrib.pop(key);done.add(node)
    for node in links:
        if tag(node) in GRADIENTS:gradient(node)
    for node,(key,target) in links.items():
        if tag(node)!="use":continue
        x,y=(float(node.get(axis,"0")) for axis in ("x","y"))
        if max(abs(x),abs(y))>32000:raise ValueError("Use offset exceeds limit")
        transform=node.get("transform","")
        node.attrib.pop(key);node.attrib.pop("x",None);node.attrib.pop("y",None)
        if x or y:node.set("transform",(transform+f" translate({x:.12g} {y:.12g})").strip())
        node.tag=T("g")
        clone=deepcopy(target);clone.attrib.pop("id",None);node.append(clone)
    if sum(1 for _ in root.iter())>5000:raise ValueError("Local reference expansion exceeds limit")
    return original

def repair_ids(root):
    """Repair invalid/duplicate identifiers after CSS is fully materialized.

    A duplicate that is a reference target is ambiguous and must be rejected.
    References are rewritten only for the supported local paint/href subset.
    Caller checks pre/post RGBA equality before accepting the result.
    """
    nodes=list(root.iter())
    groups={}
    for node in nodes:
        old=node.get("id")
        if old is not None:
            if len(old)>512 or any(ord(v)<32 for v in old):raise ValueError("Unsupported asset ID")
            groups.setdefault(old,[]).append(node)
    targets=set()
    refs=[]
    for node in nodes:
        for k,v in node.attrib.items():
            if k in HREFS and v.startswith("#") and INPUT_ID.fullmatch(v[1:]):
                targets.add(v[1:]);refs.append((node,k,v[1:],True))
            elif k in {"fill","stroke","clip-path"}:
                m=INPUT_REF.fullmatch(v)
                if m:targets.add(m[1]);refs.append((node,k,m[1],False))
    if any(len(groups.get(key,()))>1 for key in targets):
        raise ValueError("Ambiguous duplicate referenced asset ID")
    if not any(not ID.fullmatch(key) or len(items)>1 for key,items in groups.items()):return None
    reference=deepcopy(root)
    reserved=set(groups)
    mapping={};serial=0
    for key,items in groups.items():
        for i,node in enumerate(items):
            if ID.fullmatch(key) and i==0:continue
            while True:
                serial+=1;new=f"vs-repair-id-{serial}"
                if new not in reserved:break
            reserved.add(new);node.set("id",new)
            if len(items)==1:mapping[key]=new
    for node,k,old,href in refs:
        if old in mapping:
            new=mapping[old]
            node.set(k,"#"+new if href else "url(#"+new+")")
    return reference

def normalize(data):
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_ASSET:raise ValueError("SVG asset exceeds 2 MiB")
    try:raw=data.decode("utf-8-sig")
    except UnicodeError as exc:raise ValueError("SVG must be UTF-8") from exc
    raw=remove_legacy_dtd(STANDARD_DTD.sub("",raw,count=1))
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet",raw,re.I):raise ValueError("Unsupported XML declarations")
    root=ET.fromstring(raw)
    if root.tag!=T("svg"):raise ValueError("Expected an SVG root")
    # Drop nonvisual editor metadata only; reject unsupported visual structures.
    def clean(node,depth=0):
        if depth>40:raise ValueError("SVG nesting exceeds limit")
        for child in list(node):
            if tag(child) in {"metadata","title","desc"} or child.tag=="{http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd}namedview":node.remove(child)
            elif node.tag==T("defs") and child.tag=="{http://www.inkscape.org/namespaces/inkscape}path-effect":node.remove(child)
            else:clean(child,depth+1)
    clean(root)
    # Remove only known nonvisual labels, not arbitrary data-* attributes.
    for n in root.iter():
        n.attrib.pop("data-name",None)
        # Accessibility labels do not paint; avoid carrying arbitrary metadata into editable groups.
        for label in ("role","aria-label","aria-labelledby","aria-describedby"):n.attrib.pop(label,None)
        if n.get("enable-background") in {"new","accumulate"}:n.attrib.pop("enable-background")
    # Normalize quoted local paint URLs only; keep a separate original tree
    # for pixel equivalence checks. Never normalize external reference strings.
    quoted_reference=None
    for n in root.iter():
        for k in ("fill","stroke","clip-path"):
            m=QUOTED_REF.fullmatch(n.get(k,""))
            if m:
                if quoted_reference is None:quoted_reference=deepcopy(root)
                n.set(k,"url(#"+m[2]+")")
    # Only inert, already materialized Inkscape path-effect metadata is removed.
    # Do not allow a stylesheet to mask an unsafe original presentation value.
    for original in root.iter():
        for k,v in original.attrib.items():
            if k.startswith(("{http://www.inkscape.org/namespaces/inkscape}","{http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd}")) or k=="style":continue
            if k in HREFS and tag(original) in GRADIENTS|{"use"} and v.startswith("#") and INPUT_ID.fullmatch(v[1:]):continue
            if k.rsplit("}",1)[-1] in {"href","src"} or (re.search(r"(?i)(?:url\s*\(|https?:|data:|javascript:)",v) and not (k in {"fill","stroke","clip-path"} and INPUT_REF.fullmatch(v))):
                # Report the reference class without copying any URL/path or
                # SVG payload into logs. Keep the rejection itself unchanged.
                local_name=k.rsplit("}",1)[-1]
                if re.search(r"(?i)data:",v):reason="embedded data"
                elif re.search(r"(?i)(?:https?:|file:|javascript:)",v):reason="external or active URL"
                elif v.startswith("#") or re.search(r"(?i)url\s*\(\s*['\"]?#",v):reason="unsupported local fragment"
                else:reason="unsupported reference syntax"
                raise ValueError("Unsafe original reference: "+tag(original)+"/"+local_name[:40]+" ("+reason+")")
    reference=flatten(root,PAINT)
    id_reference=repair_ids(root)
    nodes=list(root.iter())
    if len(nodes)>5000:raise ValueError("SVG asset exceeds element limit")
    used=set()
    for node in nodes:
        kind=tag(node)
        if node.tag!=T(kind) or kind not in ALLOWED or (node is not root and kind=="svg"):raise ValueError("Unsupported vector element: "+kind)
        for k in list(node.attrib):
            if k.startswith(("{http://www.inkscape.org/namespaces/inkscape}","{http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd}")):node.attrib.pop(k)
        for k,v in node.attrib.items():
            if k not in ((ROOT_ATTR if node is root else PAINT|GEOM|HREFS|{"id","{http://www.w3.org/XML/1998/namespace}space"})):
                raise ValueError("Unsupported SVG attribute: "+k)
            if any(c in v for c in ("\\","@","/*")) or re.search(r"(?i)(?:url\s*\(|https?:|data:|javascript:)",v) and not REF.fullmatch(v):
                raise ValueError("External or unsupported SVG paint/reference")
            if REF.fullmatch(v) and k not in {"fill","stroke","clip-path"}:raise ValueError("Unsupported reference type")
        k=node.get("id")
        if k:
            if not ID.fullmatch(k) or k in used:raise ValueError("Invalid/duplicate asset ID")
            used.add(k)
        if node.get("transform"):matrix(node.get("transform"))
        if node.get("gradientTransform"):matrix(node.get("gradientTransform"))
    # Validate and materialize all links before any rendering.
    linked_reference=local_links(root)
    nodes=list(root.iter())
    # References are only to local gradients/clips; no recursive clip references.
    by_id={n.get("id"):n for n in nodes if n.get("id")}
    parents={child:parent for parent in nodes for child in parent}
    for node in nodes:
        for key,v in node.attrib.items():
            m=REF.fullmatch(v)
            if not m:continue
            target=by_id.get(m[1]);kinds={"clipPath"} if key=="clip-path" else {"linearGradient","radialGradient"}
            if target is None or tag(target) not in kinds or tag(parents.get(target,root))!="defs":raise ValueError("Missing or misplaced paint definition")
            ancestor=node
            while ancestor is not None:
                if tag(ancestor) in DEFS:raise ValueError("Referenced definitions cannot themselves reference definitions")
                ancestor=parents.get(ancestor)
    for axis in ("x","y"):
        if axis in root.attrib and not re.fullmatch(r"[+-]?0+(?:\.0+)?(?:px)?",root.get(axis).strip()):raise ValueError("Nonzero root offset unsupported")
        root.attrib.pop(axis,None)
    w,h=scalar(root.get("width")),scalar(root.get("height"))
    raw=root.get("viewBox")
    if raw:
        parts=re.split(r"[\s,]+",raw.strip())
        if len(parts)!=4 or any(not re.fullmatch(NUM,v) for v in parts):raise ValueError("Invalid viewBox")
        vx,vy,vw,vh=map(float,parts)
    elif w and h:vx,vy,vw,vh=0.,0.,w,h
    else:raise ValueError("Provide viewBox or absolute dimensions")
    if not all(math.isfinite(v) and abs(v)<=32000 for v in (vx,vy,vw,vh)) or min(vw,vh)<=0:raise ValueError("Invalid asset viewBox")
    if w and h and abs(w/h/(vw/vh)-1)>.005:raise ValueError("Viewport/viewBox aspect differs; normalize first")
    if root.get("preserveAspectRatio","xMidYMid meet") not in {"xMidYMid","xMidYMid meet","none"}:raise ValueError("Unsupported viewport alignment")
    if max(vw,vh)/min(vw,vh)>100:raise ValueError("Extreme asset aspect ratio")
    root.attrib.pop("version",None);root.attrib.pop("preserveAspectRatio",None)
    root.set("viewBox"," ".join(format(v,".12g") for v in (vx,vy,vw,vh)))
    factor=512/max(vw,vh)
    root.set("width",format(vw*factor,".12g"));root.set("height",format(vh*factor,".12g"))
    serial=0
    for node in nodes:
        if tag(node) in SHAPES and not node.get("id"):
            serial+=1
            while f"vs-asset-node-{serial}" in used:serial+=1
            node.set("id",f"vs-asset-node-{serial}");used.add(node.get("id"))
    if not any(tag(n) in SHAPES-{"g"} for n in nodes):raise ValueError("No editable shapes")
    im=render(root)
    if linked_reference is not None:
        for key in ("width","height","viewBox"):linked_reference.set(key,root.get(key))
        before=render(linked_reference)
        if before.size!=im.size or before.tobytes()!=im.tobytes():raise ValueError("Local reference expansion changed rendered pixels")
    if id_reference is not None:
        for key in ("width","height","viewBox"):id_reference.set(key,root.get(key))
        before=render(id_reference)
        if before.size!=im.size or before.tobytes()!=im.tobytes():raise ValueError("ID repair changed rendered pixels")
    if quoted_reference is not None:
        for key in ("width","height","viewBox"):quoted_reference.set(key,root.get(key))
        before=render(quoted_reference)
        if before.size!=im.size or before.tobytes()!=im.tobytes():raise ValueError("Quoted local paint normalization changed rendered pixels")
    if reference is not None:
        # The pre-flattened tree has only the already-validated static CSS subset.
        # Require identical rendering at the normalized viewport, no tolerance.
        for key in ("width","height","viewBox"):reference.set(key,root.get(key))
        original=render(reference)
        if original.size!=im.size or original.tobytes()!=im.tobytes():raise ValueError("CSS normalization changed rendered pixels")
    if not im.getchannel("A").getbbox():raise ValueError("Asset has no visible pixels")
    return xml(root),im

def visible_viewbox(root,im,visible_fit=True):
    vx,vy,vw,vh=map(float,root.get("viewBox").split())
    bx,by,bw,bh=vx,vy,vw,vh
    if visible_fit:
        # Fit actual alpha extent, preserving the full source viewport clip.
        # Two pixels of safety margin include antialiasing and thin strokes.
        left,top,right,bottom=im.getchannel("A").getbbox()
        left=max(0,left-2);top=max(0,top-2);right=min(im.width,right+2);bottom=min(im.height,bottom+2)
        bx=vx+left*vw/im.width;by=vy+top*vh/im.height
        bw=(right-left)*vw/im.width;bh=(bottom-top)*vh/im.height
        # Bound extreme zoom for tiny specks. Keep opaque backgrounds intact.
        if min(bw/vw,bh/vh)<.025:bx,by,bw,bh=vx,vy,vw,vh
    return bx,by,bw,bh

def build_group(data,document,box,*,visible_fit=False):
    """Clone all source geometry and remap IDs and local paint refs per insertion."""
    normalized,im=normalize(data);root=ET.fromstring(normalized)
    x,y,X,Y=map(float,box)
    if not all(math.isfinite(v) for v in (x,y,X,Y)) or min(X-x,Y-y)<=0:raise ValueError("Invalid placement")
    vx,vy,vw,vh=map(float,root.get("viewBox").split())
    bx,by,bw,bh=visible_viewbox(root,im,visible_fit)
    s=min((X-x)/bw,(Y-y)/bh);tx=(x+X-bw*s)/2-bx*s;ty=(y+Y-bh*s)/2-by*s
    occupied={n.get("id") for n in document.iter() if n.get("id")}
    serial=1
    while any(k.startswith(f"vs-ins-{serial}-") for k in occupied):serial+=1
    prefix=f"vs-ins-{serial}-";ids={}
    for i,node in enumerate(root.iter(),1):
        if node.get("id"):
            old=node.get("id");ids[old]=prefix+str(i);node.set("id",ids[old])
    for node in root.iter():
        for k,v in list(node.attrib.items()):
            m=REF.fullmatch(v)
            if m:node.set(k,"url(#"+ids[m[1]]+")")
    # Keep the asset's own clipping viewport, including its inherited paints.
    wrapper=ET.Element(T("g"),{"id":prefix+"group","transform":f"matrix({s:.12g} 0 0 {s:.12g} {tx:.12g} {ty:.12g})","data-vs-asset":digest(normalized)})
    defs=ET.SubElement(wrapper,T("defs"))
    clip=ET.SubElement(defs,T("clipPath"),{"id":prefix+"viewport","clipPathUnits":"userSpaceOnUse"})
    ET.SubElement(clip,T("rect"),{"id":prefix+"viewport-rect","x":str(vx),"y":str(vy),"width":str(vw),"height":str(vh)})
    content=ET.SubElement(wrapper,T("g"),{"id":prefix+"content","clip-path":"url(#"+prefix+"viewport)"})
    inherited={k:v for k,v in root.attrib.items() if k in PAINT or k==SPACE}
    inner=ET.SubElement(content,T("g"),{"id":prefix+"paint",**inherited})
    for child in list(root):inner.append(child)
    return wrapper
