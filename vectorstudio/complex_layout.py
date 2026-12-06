"""Render hierarchical scenes into independently editable native SVG objects."""
import json,math
from xml.etree import ElementTree as ET
from .complex_scene import validate,boxes
from .svg_document import SVGDocument,NS
from .bio_components import DEFAULTS,insert as component,validate as params_validate
from .bio_palette import parameters
from .bio_links import local_bounds
from .ai_assets import resolve
from .ai_layout import overlap
from .orthogonal_router import adaptive_route
from .manual_connector import attributes

def fmt(n):return format(n,".8g")
def add(doc,key,kind,attrs):
    if key in {n.get("id") for n in doc.root.iter()}:raise ValueError("Duplicate object ID")
    doc.change(lambda:ET.SubElement(doc.root,"{"+NS+"}"+kind,{"id":key,**{k:str(v) for k,v in attrs.items()}}))
    return key
def text(doc,label,x,y,size,color="#334155",center=False,bold=False):
    key=doc.add_text(label,x,y,size=size,color=color)
    def style():
        if center:doc.nodes[key].set("text-anchor","middle")
        if bold:doc.nodes[key].set("font-weight","bold")
    if center or bold:doc.change(style)
    return key
def fitted(b,w,h):
    x,y,X,Y=b;s=min((X-x)/w,(Y-y)/h)
    cx,cy=(x+X)/2,(y+Y)/2
    return (cx-w*s/2,cy-h*s/2,cx+w*s/2,cy+h*s/2),s
def routed_path(doc,edge,points,color):
    a,b=points[-2:];head=min(9,math.hypot(b[0]-a[0],b[1]-a[1])*.65)
    if head<3:raise ValueError("Final route segment too short")
    attrs=attributes(a,b,edge["relation"],color,1.8,head)
    d="M "+" L ".join(fmt(x)+" "+fmt(y) for x,y in points[:-1])
    d+=" L "+fmt(b[0])+" "+fmt(b[1])
    # Append only arrowhead or inhibition bar subpath.
    tail=attrs["d"].split(" M ",1)
    if len(tail)>1:d+=" M "+tail[1]
    key="vs-route-"+edge["id"]
    return add(doc,key,"path",{"d":d,"fill":"none","stroke":color,"stroke-width":"1.8","stroke-linecap":"round","stroke-linejoin":"round",
        "data-vs-route-relation":edge["relation"],"data-vs-route-evidence":edge["evidence"]})

def build(spec,library=None):
    spec=validate(spec);scene=spec["scene"];W,H=spec["canvas"]
    region_boxes,slots=boxes(spec)
    # Scale typography to the default 180 mm proof width (6 pt target),
    # while respecting each slot. Audit reports text that still cannot fit.
    proof_font=max(16,math.ceil(6*25.4*W/(180*72)))
    # Sibling region overlaps are explicit composition errors, not hidden.
    warnings=[]
    for i,a in enumerate(spec["regions"]):
        for b in spec["regions"][i+1:]:
            if a["parent"]==b["parent"] and overlap(region_boxes[a["id"]],region_boxes[b["id"]]):
                warnings.append({"code":"region_overlap","regions":[a["id"],b["id"]]})
    doc=SVGDocument.blank(W,H)
    text(doc,scene["title"],28,44,min(30,(W-56)/(len(scene["title"])*.9)),bold=True)
    regions={}
    for r in spec["regions"]:
        x,y,X,Y=region_boxes[r["id"]]
        key=add(doc,"vs-region-"+r["id"],"rect",{"x":fmt(x),"y":fmt(y),"width":fmt(X-x),"height":fmt(Y-y),"rx":12,
            "fill":r["fill"],"stroke":r["stroke"],"stroke-width":1.5,"data-vs-region-kind":r["kind"]})
        label=text(doc,r["label"],x+12,y+26,min(proof_font,(X-x-24)/(max(1,len(r["label"]))*0.78)),bold=True)
        regions[r["id"]]={"object":key,"label":label,"box":[x,y,X,Y],"parent":r["parent"],"kind":r["kind"]}
    nodes={n["id"]:n for n in scene["nodes"]}
    objects={};labels={};footprints={};artwork_boxes={};label_obstacles={};assets=[];external=set()
    for p in sorted(spec["placements"],key=lambda x:x["layer"]):
        key=p["node"];n=nodes[key];x,y,X,Y=slots[key]
        if X-x<38 or Y-y<42:raise ValueError("Node slot too small: "+key)
        label_needed=n["kind"]=="asset" or "label" not in DEFAULTS[n["kind"]]
        image_box=(x,y,X,Y-max(24,proof_font+7)) if label_needed else (x,y,X,Y)
        if image_box[3]-image_box[1]<18:raise ValueError("Insufficient image space: "+key)
        if n["kind"]=="asset":
            aid,data,sources=resolve(library,n)
            from .asset_svg import normalize,visible_viewbox
            normalized,im=normalize(data)
            root=ET.fromstring(normalized);_,_,w,h=visible_viewbox(root,im)
            fit,_=fitted(image_box,w,h)
            objects[key]=doc.add_asset(data,image_box,sources=sources,visible_fit=True)
            assets.append({"node":key,"asset_id":aid,"sources":sources,"publication_license_review_required":True})
        else:
            params=parameters(n["kind"],scene["palette"],{});params.update(n["params"]);params=params_validate(n["kind"],params)
            b=local_bounds(n["kind"],json.dumps(params,sort_keys=True,separators=(",",":")))
            fit,s=fitted(image_box,b[2]-b[0],b[3]-b[1])
            # Keep exact native component metadata, using transform for layout scale.
            cx=(fit[0]+fit[2])/2-(b[0]+b[2])*s/2;cy=(fit[1]+fit[3])/2-(b[1]+b[3])*s/2
            obj=component(doc,n["kind"],params,((x+X)/2,(y+Y)/2))
            doc.change(lambda:doc.nodes[obj].set("transform",f"translate({fmt(cx)} {fmt(cy)}) scale({fmt(s)})"))
            objects[key]=obj
        if label_needed:
            external.add(key)
            size=min(proof_font,(X-x-4)/(max(1,len(n["label"]))*0.78))
            if size<8:warnings.append({"code":"small_label","node":key,"font_px":size})
            labels[key]=text(doc,n["label"],(x+X)/2,Y-5,max(4,size),center=True)
            # Reserve the label independently so a route can leave an artwork
            # from its lower or offset side without treating blank padding as ink.
            tw=min(X-x,max(4,size)*len(n["label"])*.78)
            label_obstacles["label:"+key]=((x+X-tw)/2,Y-5-max(4,size),(x+X+tw)/2,Y-5+max(4,size)*.25)
        artwork_boxes[key]=fit
        footprints[key]=(fit[0],fit[1],fit[2],fit[3]) if not label_needed else (min(x,fit[0]),fit[1],max(X,fit[2]),Y)
    keys=list(footprints)
    for i,a in enumerate(keys):
        for b in keys[i+1:]:
            if overlap(footprints[a],footprints[b]):warnings.append({"code":"node_overlap","nodes":[a,b]})
    edges=[];edge_label_boxes=[]
    for e in scene["edges"]:
        a,b=e["source"],e["target"];sides=("left","right","top","bottom")
        try:
            points,gap=adaptive_route(a,b,{**artwork_boxes,**label_obstacles},(W,H))
            color={"supplied":"#334155","hypothesis":"#A16419","illustrative":"#748092"}[e["evidence"]]
            key=routed_path(doc,e,points,color)
            item={"edge":e["id"],"object":key,"points":points,"dynamic":False,"evidence":e["evidence"],"routed":True,"clearance_px":gap}
            if e["label"]:
                # Put text in a reserved clear space only; otherwise report.
                placed=False;label=e["label"];tw=max(30,len(label)*proof_font*.68)
                segments=sorted(zip(points,points[1:]),key=lambda ab:-math.dist(*ab))
                for u,v in segments:
                    cx=(u[0]+v[0])/2;cy=(u[1]+v[1])/2-12
                    box=(cx-tw/2,cy-proof_font,cx+tw/2,cy+proof_font*.25)
                    if box[0]>20 and box[2]<W-20 and box[1]>70 and not any(overlap(box,f) for f in [*footprints.values(),*edge_label_boxes]):
                        item["label"]=text(doc,label,cx,cy,proof_font,color,center=True);edge_label_boxes.append(box);placed=True;break
                if not placed:warnings.append({"code":"edge_label_unplaced","edge":e["id"],"label":label})
            edges.append(item)
        except ValueError as exc:
            warnings.append({"code":"route_unresolved","edge":e["id"],"reason":str(exc)})
            edges.append({"edge":e["id"],"routed":False,"evidence":e["evidence"]})
    if scene["note"]:text(doc,scene["note"],28,H-40,min(13,(W-56)/(max(1,len(scene["note"]))*1.05)))
    text(doc,"Draft schematic | dark: supplied | amber: hypothesis | grey: illustrative",28,H-20,proof_font)
    return doc,{"mode":scene["mode"],"canvas":[W,H],"regions":regions,"nodes":objects,"labels":labels,"edges":edges,"assets":assets,
        "footprints":{k:list(v) for k,v in footprints.items()},"warnings":warnings,"publication_ready":False,"scientific_review_required":True,
        "layout":"hierarchical panel/compartment/inset; explicit painter order; orthogonal static routes"}
