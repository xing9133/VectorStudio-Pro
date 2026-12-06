"""V3.5.3 deterministic scene placement, bounding-box checks, native connectors.

Initial layout is a stable graph-ordered grid. Crossing/obstruction detection is
diagnostic only: this is not yet a general automatic obstacle-routing solver.
"""
from collections import deque
import json,math
from .ai_scene import validate
from .bio_components import DEFAULTS,insert as component
from .bio_palette import parameters
from .bio_links import local_bounds,insert as link
from .svg_document import SVGDocument
from .manual_connector import describe as connector_info
from .ai_assets import resolve

def order_nodes(scene):
    ids=[n["id"] for n in scene["nodes"]]
    adj={k:[] for k in ids};indeg={k:0 for k in ids}
    for e in scene["edges"]:
        if e["relation"]=="line":continue
        adj[e["source"]].append(e["target"]);indeg[e["target"]]+=1
    q=deque(k for k in ids if not indeg[k]);out=[]
    while q:
        k=q.popleft();out.append(k)
        for j in adj[k]:
            indeg[j]-=1
            if not indeg[j]:q.append(j)
    cycle=len(out)!=len(ids)
    out.extend(k for k in ids if k not in out)
    return out,cycle

def overlap(a,b):
    return min(a[2],b[2])-max(a[0],b[0])>1 and min(a[3],b[3])-max(a[1],b[1])>1

def intersects_segment(start,end,box):
    # Liang-Barsky clipping; ignore boundary-only contact.
    x,y=start;X,Y=end;lo,hi=0.,1.
    for p,q in ((x-X,x-box[0]),(X-x,box[2]-x),(y-Y,y-box[1]),(Y-y,box[3]-y)):
        if abs(p)<1e-9:
            if q<0:return False
        elif p<0:lo=max(lo,q/p)
        else:hi=min(hi,q/p)
        if lo>hi:return False
    return hi-lo>1e-6

def build(scene,library=None):
    scene=validate(scene)
    order,cycle=order_nodes(scene)
    nodes={n["id"]:n for n in scene["nodes"]}
    resolved={};bounds={};params={}
    for key,n in nodes.items():
        if n["kind"]=="asset":
            resolved[key]=resolve(library,n)
            w,h=n["size"];bounds[key]=(-w/2,-h/2,w/2,h/2)
        else:
            p=parameters(n["kind"],scene["palette"],{})
            p.update(n["params"])
            from .bio_components import validate as check
            p=check(n["kind"],p);params[key]=p
            bounds[key]=local_bounds(n["kind"],json.dumps(p,sort_keys=True,separators=(",",":")))
    cols=min(4,len(order));rows=math.ceil(len(order)/cols)
    # Large components receive a wider grid; fail rather than clip a canvas.
    cell_w=max(270,math.ceil(max(b[2]-b[0] for b in bounds.values())+120))
    cell_h=max(245,math.ceil(max(b[3]-b[1] for b in bounds.values())+100))
    W=max(900,cols*cell_w+100);H=max(540,rows*cell_h+180)
    doc=SVGDocument.blank(W,H)
    doc.add_text(scene["title"],35,42,size=min(28,(W-70)/(len(scene["title"])*1.1)))
    positions={};boxes={};objects={};labels={};asset_records=[];warnings=[]
    if cycle:warnings.append({"code":"cycle","message":"Directed cycle retained; inspect edge layout."})
    for i,key in enumerate(order):
        n=nodes[key];b=bounds[key]
        row,col=divmod(i,cols)
        if scene["mode"]=="workflow" and row%2:col=cols-1-col
        gx=50+(col+.5)*(W-100)/cols;gy=80+(row+.5)*(H-180)/rows
        if "position" in n:
            u,v=n["position"];gx=50+u*(W-100);gy=80+v*(H-180)
        # position describes the visual bounding box center.
        x=gx-(b[0]+b[2])/2;y=gy-(b[1]+b[3])/2
        box=(x+b[0],y+b[1],x+b[2],y+b[3])
        if box[0]<20 or box[1]<65 or box[2]>W-20 or box[3]>H-85:raise ValueError("Node exceeds drawing area: "+key)
        positions[key]=(gx,gy);boxes[key]=box
        if n["kind"]=="asset":
            aid,data,sources=resolved[key]
            objects[key]=doc.add_asset(data,box,sources=sources)
            asset_records.append({"node":key,"asset_id":aid,"sources":sources,"publication_license_review_required":True})
        else:objects[key]=component(doc,n["kind"],params[key],(x,y))
        if n["kind"]=="asset" or "label" not in DEFAULTS[n["kind"]]:
            label=n["label"];size=min(16,(cell_w-30)/max(1,len(label)*1.08))
            label_key=doc.add_text(label,gx,box[3]+24,size=size)
            doc.change(lambda:doc.nodes[label_key].set("text-anchor","middle"))
            labels[key]=label_key
    for i,a in enumerate(order):
        for b in order[i+1:]:
            if overlap(boxes[a],boxes[b]):warnings.append({"code":"node_overlap","nodes":[a,b]})
    edge_records=[]
    for e in scene["edges"]:
        a,b=e["source"],e["target"];x,y=positions[a];X,Y=positions[b]
        horizontal=abs(X-x)>=abs(Y-y)
        side_a,side_b=(("right","left") if X>=x else ("left","right")) if horizontal else (("bottom","top") if Y>=y else ("top","bottom"))
        color={"supplied":"#334155","hypothesis":"#9B681D","illustrative":"#64748B"}[e["evidence"]]
        if nodes[a]["kind"]!="asset" and nodes[b]["kind"]!="asset":
            k=link(doc,objects[a],objects[b],start_side=side_a,end_side=side_b,kind=e["relation"],color=color)
            dynamic=True
        else:
            def anchor(box,side):
                x,y,X,Y=box;cx,cy=(x+X)/2,(y+Y)/2
                return {"right":(X,cy),"left":(x,cy),"bottom":(cx,Y),"top":(cx,y)}[side]
            start,end=anchor(boxes[a],side_a),anchor(boxes[b],side_b)
            k=doc.add_connector(start,end,kind=e["relation"],color=color)
            dynamic=False
            warnings.append({"code":"static_asset_link","edge":e["id"]})
        info=connector_info(doc.nodes[k])
        for other,box in boxes.items():
            if other not in (a,b) and intersects_segment(info["start"],info["end"],box):
                warnings.append({"code":"edge_obstruction","edge":e["id"],"node":other})
        edge_label=e["label"]
        if e["evidence"]!="supplied":edge_label=(edge_label+" / " if edge_label else "")+e["evidence"]
        if edge_label:
            sx,sy=info["start"];ex,ey=info["end"]
            cx,cy=(sx+ex)/2,(sy+ey)/2-12
            label=doc.add_text(edge_label,cx,cy,size=13,color=color)
            doc.change(lambda:doc.nodes[label].set("text-anchor","middle"))
            warnings.append({"code":"edge_label_visual_review","edge":e["id"]})
        edge_records.append({"edge":e["id"],"object":k,"dynamic":dynamic,"evidence":e["evidence"]})
    doc.add_text("Draft schematic - verify scientific relationships and asset rights.",35,H-45,size=15)
    if scene["note"]:doc.add_text(scene["note"],35,H-19,size=min(14,(W-70)/(len(scene["note"])*1.1)))
    report={"mode":scene["mode"],"canvas":[W,H],"nodes":objects,"labels":labels,"edges":edge_records,"assets":asset_records,"warnings":warnings,
            "publication_ready":False,"scientific_review_required":True,"layout":"graph-ordered grid; straight connectors; visual review required"}
    return doc,report
