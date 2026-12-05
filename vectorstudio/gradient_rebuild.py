"""Conservative native gradient reconstruction of explicitly selected color bands.

Only consecutive root-level opaque flat polygon/rectangle shapes are supported.
The union preserves the silhouette; actual source and SVG renders govern acceptance.
No semantic inference, no raster embedding, no automatic global replacement.
"""
import math
import re
from copy import deepcopy
from xml.etree import ElementTree as ET
import numpy as np
import pathops
from .spatial_paths import polygons
from .svg_document import NS,tag,render,white

S="{"+NS+"}"
COMMON={"id","fill","fill-rule","fill-opacity","stroke","stroke-width","stroke-opacity","opacity","data-name","data-structure-kind"}
def shape(node):
    kind=tag(node)
    allowed=COMMON|({"d"} if kind=="path" else {"x","y","width","height"} if kind=="rect" else set())
    if kind not in {"path","rect"} or set(node.attrib)-allowed or len(node) or not re.fullmatch(r"#[0-9a-fA-F]{6}",node.get("fill","")):
        raise ValueError("Only plain solid polygon paths and rectangles are supported")
    if node.get("stroke","none")!="none" or node.get("opacity","1") not in {"1","1.0"} or node.get("fill-opacity","1") not in {"1","1.0"}:
        raise ValueError("Transparent or stroked bands are not supported")
    p=pathops.Path()
    if node.get("fill-rule","nonzero") not in {"nonzero","evenodd"}:raise ValueError("Invalid fill rule")
    p.fillType=pathops.FillType.EVEN_ODD if node.get("fill-rule")=="evenodd" else pathops.FillType.WINDING
    if kind=="rect":
        x,y,w,h=map(float,[node.get("x","0"),node.get("y","0"),node.get("width","0"),node.get("height","0")])
        if not all(math.isfinite(v) and abs(v)<=32000 for v in (x,y,w,h)) or min(w,h)<=0:raise ValueError("Invalid rectangle")
        rings=[[(x,y),(x+w,y),(x+w,y+h),(x,y+h)]]
    else:
        parts=polygons(node.get("d",""))
        if not parts:raise ValueError("Unsupported polygon path")
        rings=[]
        for d,_ in parts:
            tokens=d.split()
            rings.append([(float(tokens[i+1]),float(tokens[i+2])) for i in range(0,len(tokens)-1,3)])
    count=sum(map(len,rings))
    if count>20000:raise ValueError("Too many vertices in one band")
    for ring in rings:
        p.moveTo(*ring[0])
        for v in ring[1:]:p.lineTo(*v)
        p.close()
    return p,count

def union_path(paths):
    combined=paths[0]
    for p in paths[1:]:combined=pathops.op(combined,p,pathops.PathOp.UNION)
    commands=[];vertices=0
    for verb,pts in combined:
        if verb==pathops.PathVerb.CLOSE:commands.append("Z");continue
        if verb not in {pathops.PathVerb.MOVE,pathops.PathVerb.LINE}:raise ValueError("Unexpected union curve")
        commands.append(("M" if verb==pathops.PathVerb.MOVE else "L")+" "+" ".join(format(v,".8g") for v in pts[0]))
        vertices+=1
    if not vertices:raise ValueError("Empty silhouette")
    return combined," ".join(commands),vertices

def fit_model(x,y,rgb,bbox):
    """Evaluate bounded linear/radial candidates; interpolate 9 median stops."""
    l,t,r,b=bbox;cx,cy=(l+r)/2,(t+b)/2;rx,ry=(r-l)/2,(b-t)/2
    options=[]
    for angle in range(0,180,15):
        a=math.radians(angle);u,v=math.cos(a),math.sin(a)
        projections=[i*u+j*v for i in (l,r) for j in (t,b)]
        low,high=min(projections),max(projections)
        if high-low<1:continue
        q=np.clip((x*u+y*v-low)/(high-low),0,1)
        options.append(("linear",q,{"x1":str(low*u),"y1":str(low*v),"x2":str(high*u),"y2":str(high*v)}))
    q=np.clip(np.sqrt(((x-cx)/rx)**2+((y-cy)/ry)**2),0,1)
    options.append(("radial",q,{"cx":"0","cy":"0","r":"1","gradientTransform":f"translate({cx} {cy}) scale({rx} {ry})"}))
    best=None;offsets=np.linspace(0,1,9)
    for kind,q,attrs in options:
        stops=[];locations=[]
        for i,z in enumerate(offsets):
            selected=np.abs(q-z)<=.06250001
            if np.count_nonzero(selected)>=8:
                stops.append(np.median(rgb[selected],axis=0));locations.append(z)
        if len(stops)<5:continue
        colors=np.column_stack([np.interp(offsets,locations,np.asarray(stops)[:,k]) for k in range(3)])
        if np.max(np.ptp(colors,axis=0))<10:continue
        colors=np.rint(colors).astype(np.uint8)
        prediction=np.column_stack([np.interp(q,offsets,colors[:,k]) for k in range(3)])
        error=float(np.abs(prediction-rgb).mean())
        if best is None or error<best[0]:best=(error,kind,attrs,colors)
    if best is None:raise ValueError("No supported varying gradient")
    return best

def replace(root,nodes,reference):
    if not 3<=len(nodes)<=64:raise ValueError("Select 3–64 consecutive opaque color bands")
    if any(root.get(k) is not None for k in ("transform","style","stroke","filter","mask","clip-path","opacity","display","visibility")) or root.get("data-vs-locked")=="1":
        raise ValueError("Unsupported root presentation")
    children=list(root);positions=sorted(children.index(n) for n in nodes)
    if positions!=list(range(positions[0],positions[-1]+1)):raise ValueError("Color bands must be consecutive root objects")
    if len(set(n.get("fill") for n in nodes))<3:raise ValueError("At least three distinct colors required")
    ids={n.get("id") for n in nodes}
    refs=set()
    for n in root.iter():
        for k,v in n.attrib.items():
            if k!="id":refs.update(re.findall(r"#([\w.-]+)",v))
    if ids & refs:raise ValueError("Referenced band cannot be merged")
    shapes=[shape(n) for n in nodes]
    count=sum(v for _,v in shapes)
    if count>50000:raise ValueError("Too many selected vertices")
    silhouette,d,after_count=union_path([p for p,_ in shapes])
    if after_count>=count:raise ValueError("Union does not reduce coordinate count")
    l,t,r,b=silhouette.bounds;W,H=reference.size
    if not(0<=l<r<=W and 0<=t<b<=H) or min(r-l,b-t)<12:raise ValueError("Unsupported silhouette bounds")
    box=(max(0,math.floor(l)-2),max(0,math.floor(t)-2),min(W,math.ceil(r)+2),min(H,math.ceil(b)+2))
    if (box[2]-box[0])*(box[3]-box[1])>1_000_000:raise ValueError("Selected region exceeds one megapixel")
    isolated=ET.Element(root.tag,dict(root.attrib))
    for node in nodes:isolated.append(deepcopy(node))
    old_alpha=np.asarray(render(isolated).getchannel("A").crop(box))
    # Fit only fully opaque samples inside the original selected silhouette.
    rgb=np.asarray(reference.convert("RGB").crop(box))
    alpha=np.asarray(reference.getchannel("A").crop(box))
    mask=(old_alpha==255)&(alpha==255)
    yy,xx=np.nonzero(mask)
    if len(xx)<100:raise ValueError("Too little opaque sample area")
    step=max(1,math.ceil(len(xx)/25000))
    xx,yy=xx[::step],yy[::step]
    fit_error,kind,attrs,colors=fit_model(xx+box[0]+.5,yy+box[1]+.5,rgb[yy,xx],(l,t,r,b))
    if fit_error>5:raise ValueError("Source colors do not fit a smooth gradient")
    used={n.get("id") for n in root.iter()}
    k=1
    while f"vs-gradient-{k}" in used:k+=1
    gid=f"vs-gradient-{k}"
    defs=next((n for n in root if tag(n)=="defs"),None)
    if defs is None:defs=ET.Element(S+"defs")
    gradient=ET.SubElement(defs,S+("linearGradient" if kind=="linear" else "radialGradient"),{"id":gid,"gradientUnits":"userSpaceOnUse",**attrs})
    for i,c in enumerate(colors):ET.SubElement(gradient,S+"stop",{"offset":str(i/8),"stop-color":"#%02x%02x%02x"%tuple(c)})
    path=ET.Element(S+"path",{"id":children[positions[0]].get("id"),"d":d,"fill":"url(#"+gid+")","fill-rule":"nonzero","stroke":"none"})
    isolated.clear();isolated.attrib.update(root.attrib);isolated.append(deepcopy(defs));isolated.append(deepcopy(path))
    new_alpha=np.asarray(render(isolated).getchannel("A").crop(box))
    alpha_delta=np.abs(old_alpha.astype(np.int16)-new_alpha.astype(np.int16))
    if float(alpha_delta.mean())>.3 or int(alpha_delta.max())>96:raise ValueError("Silhouette alpha changed beyond limit")
    for node in nodes:root.remove(node)
    root.insert(positions[0],path)
    if defs not in list(root):root.insert(0,defs)
    return {"kind":kind,"bands_before":len(nodes),"bands_after":1,"vertices_before":count,"vertices_after":after_count,"fit_mae":fit_error,"box":list(box),"alpha_mae":float(alpha_delta.mean()),"gradient_id":gid}


def suggest(root,region,limit=20):
    """Read-only spatial/color prefilter, not gradient identification.

    Contiguous groups are mandatory to preserve the existing painter order.
    Bounds intersection is a cheap heuristic; the full gradient operation
    still has to pass union, silhouette and actual-render checks.
    """
    if len(region)!=4 or not all(math.isfinite(v) for v in region):raise ValueError("Invalid gradient region")
    x,y,X,Y=region
    if min(X-x,Y-y)<12 or (X-x)*(Y-y)>1_000_000:raise ValueError("Select a local region up to one megapixel")
    if type(limit) is not int or not 1<=limit<=30:raise ValueError("Invalid candidate limit")
    if any(root.get(k) is not None for k in ("transform","style","stroke","filter","mask","clip-path","opacity","display","visibility")) or root.get("data-vs-locked")=="1":
        raise ValueError("Unsupported root presentation")
    children=list(root)
    if len(children)>8000:raise ValueError("Too many root objects; use manual selection")
    refs=set()
    for node in root.iter():
        for k,v in node.attrib.items():
            if k!="id":refs.update(re.findall(r"#([\w.-]+)",v))
    rows=[];total_vertices=0
    for node in children:
        item=None;key=node.get("id")
        if key and key not in refs:
            try:
                p,count=shape(node)
                total_vertices+=count
                if total_vertices>2_000_000:raise ValueError("Scan exceeds vertex budget")
                a,b,A,B=p.bounds
                if x<=a<A<=X and y<=b<B<=Y:
                    color=tuple(int(node.get("fill")[j:j+2],16) for j in (1,3,5))
                    item=(key,(a,b,A,B),color,count)
            except (TypeError,ValueError):
                if total_vertices>2_000_000:raise ValueError("Scan exceeds vertex budget")
        rows.append(item)
    def nearby(a,b):
        return a[0]<=b[2]+1 and a[2]+1>=b[0] and a[1]<=b[3]+1 and a[3]+1>=b[1]
    candidates=[]
    for start,row in enumerate(rows):
        if row is None:continue
        run=[]
        for item in rows[start:start+8]:
            if item is None:break
            if run and not any(nearby(item[1],r[1]) for r in run):break
            run.append(item)
            if len(run)<3:continue
            colors=np.asarray([r[2] for r in run],dtype=np.int16)
            if len({r[2] for r in run})<3:continue
            span=int(np.ptp(colors,axis=0).max())
            if not 10<=span<=110:continue
            if np.abs(np.diff(colors,axis=0)).max()>65:continue
            a=min(r[1][0] for r in run);b=min(r[1][1] for r in run)
            A=max(r[1][2] for r in run);B=max(r[1][3] for r in run)
            count=sum(r[3] for r in run)
            if min(A-a,B-b)<12 or count>50000:continue
            candidates.append({"ids":[r[0] for r in run],"box":[a,b,A,B],"bands":len(run),"vertices":count,"color_span":span})
    candidates.sort(key=lambda r:(-r["bands"],-r["vertices"],r["color_span"],r["ids"][0]))
    # Avoid displaying many nested windows of the very same band set.
    kept=[]
    for row in candidates:
        ids=set(row["ids"])
        if any(len(ids & set(k["ids"]))/len(ids | set(k["ids"]))>=.65 for k in kept):continue
        kept.append(row)
        if len(kept)>=limit:break
    return {"candidates":kept,"eligible_local_bands":sum(r is not None for r in rows),"human_review_required":True}
