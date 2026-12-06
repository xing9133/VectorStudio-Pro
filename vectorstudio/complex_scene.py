"""Bounded hierarchical scientific composition protocol, separate from legacy scenes.

All boxes are [left, top, width, height] fractions of their parent rectangle.
Regions are explicit illustrations, not inferred biological compartments.
"""
from .ai_scene import validate as scene_validate,obj,ident,number,string,sequence
import re,json

def box(v):
    if not isinstance(v,list) or len(v)!=4:raise ValueError("Expected normalized rectangle")
    x,y,w,h=[number(a,0,1) for a in v]
    if w<.04 or h<.04 or x+w>1.0000001 or y+h>1.0000001:raise ValueError("Rectangle outside parent")
    return [x,y,w,h]
def color(v):
    if not isinstance(v,str) or not re.fullmatch("#[0-9a-fA-F]{6}",v):raise ValueError("Expected hex color")
    return v

def validate(doc):
    obj(doc,("version","scene","canvas","regions","placements"))
    if type(doc["version"]) is not int or doc["version"]!=1:raise ValueError("Unsupported composition version")
    scene=scene_validate(doc["scene"])
    canvas=doc["canvas"]
    if not isinstance(canvas,list) or len(canvas)!=2 or any(type(x) is not int or not 640<=x<=4000 for x in canvas) or canvas[0]*canvas[1]>8_000_000:raise ValueError("Canvas outside composition limit")
    ids={"canvas"};regions=[];depth={"canvas":0}
    for r in sequence(doc["regions"],16):
        obj(r,("id","parent","kind","label","box"),("fill","stroke"))
        key=ident(r["id"]);parent=ident(r["parent"])
        if key in ids or parent not in ids or depth[parent]>=3:raise ValueError("Regions require unique IDs, parent-first ordering and depth <=3")
        if r["kind"] not in ("panel","compartment","inset"):raise ValueError("Unknown region kind")
        if r["kind"]=="panel" and parent!="canvas":raise ValueError("Panel must be top-level")
        regions.append({"id":key,"parent":parent,"kind":r["kind"],"label":string(r["label"],60),"box":box(r["box"]),
                        "fill":color(r.get("fill","#F6F9FB")),"stroke":color(r.get("stroke","#A5B6C4"))})
        ids.add(key);depth[key]=depth[parent]+1
    nodes={n["id"] for n in scene["nodes"]};seen=set();placements=[]
    for p in sequence(doc["placements"],24,1):
        obj(p,("node","region","box"),("layer",))
        key=ident(p["node"]);region=ident(p["region"])
        if key not in nodes or key in seen or region not in ids:raise ValueError("Invalid node placement")
        layer=p.get("layer",0)
        if type(layer) is not int or not -10<=layer<=10:raise ValueError("Invalid layer")
        placements.append({"node":key,"region":region,"box":box(p["box"]),"layer":layer});seen.add(key)
    if seen!=nodes:raise ValueError("Every node must have one placement")
    return {"version":1,"scene":scene,"canvas":canvas,"regions":regions,"placements":placements}

def loads(raw):
    if not isinstance(raw,(str,bytes)) or len(raw)>256*1024:raise ValueError("Composition exceeds limit")
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("Duplicate composition field")
            d[k]=v
        return d
    return validate(json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("Invalid constant"))))
def dumps(doc):return json.dumps(validate(doc),ensure_ascii=False,indent=2,allow_nan=False)

def absolute(parent,relative):
    x,y,X,Y=parent;u,v,w,h=relative
    return (x+u*(X-x),y+v*(Y-y),x+(u+w)*(X-x),y+(v+h)*(Y-y))

def boxes(doc):
    W,H=doc["canvas"];frames={"canvas":(28,78,W-28,H-52)};regions={}
    for r in doc["regions"]:
        b=absolute(frames[r["parent"]],r["box"]);x,y,X,Y=b
        if X-x<110 or Y-y<95:raise ValueError("Region too small: "+r["id"])
        regions[r["id"]]=b
        frames[r["id"]]=(x+12,y+34,X-12,Y-12)
    return regions,{p["node"]:absolute(frames[p["region"]],p["box"]) for p in doc["placements"]}
