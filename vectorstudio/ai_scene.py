"""V3.5.1 strict, versioned and bounded scene protocol.

A scene is a reviewed drawing specification, never biological evidence.
It contains no executable code, SVG markup, URLs or arbitrary file paths.
"""
import json,math,re
from copy import deepcopy
from .bio_components import DEFAULTS,validate as component_params
from .bio_palette import PALETTES

SCHEMA=1
MODES=("mechanism","workflow","graphical_abstract")
RELATIONS=("arrow","inhibition","line")
EVIDENCE=("supplied","hypothesis","illustrative")
ID=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}\Z")
HASH=re.compile(r"[0-9a-f]{64}\Z")
MAX_BYTES=128*1024

def obj(v,required,optional=()):
    if not isinstance(v,dict) or not set(required)<=v.keys() or set(v)-set(required)-set(optional):
        raise ValueError("Invalid fields: expected "+", ".join(required))
def string(v,limit=120,empty=False):
    if not isinstance(v,str) or len(v)>limit or (not empty and not v.strip()) or any(ord(c)<32 or c in "<>" for c in v):
        raise ValueError("Invalid scene text")
    return v.strip()
def ident(v):
    if not isinstance(v,str) or not ID.fullmatch(v):raise ValueError("Invalid scene identifier")
    return v
def number(v,lo,hi):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError("Invalid numeric scene value")
    return v
def pair(v,lo,hi):
    if not isinstance(v,list) or len(v)!=2:raise ValueError("Expected coordinate pair")
    return [number(x,lo,hi) for x in v]
def sequence(v,maxlen,minlen=0):
    if not isinstance(v,list) or not minlen<=len(v)<=maxlen:raise ValueError("Invalid scene array length")
    return v

def validate(scene):
    obj(scene,("version","mode","title","nodes","edges"),("palette","note"))
    if type(scene["version"]) is not int or scene["version"]!=SCHEMA or scene["mode"] not in MODES:
        raise ValueError("Unsupported scene version or mode")
    out={"version":SCHEMA,"mode":scene["mode"],"title":string(scene["title"],100),"palette":scene.get("palette","muted"),"note":string(scene.get("note",""),240,True),"nodes":[],"edges":[]}
    if out["palette"] not in PALETTES:raise ValueError("Unknown palette")
    seen=set()
    for n in sequence(scene["nodes"],24,1):
        obj(n,("id","kind","label"),("params","asset_id","asset_query","position","size"))
        key=ident(n["id"])
        if key in seen:raise ValueError("Duplicate node ID")
        seen.add(key);kind=n["kind"]
        if kind not in DEFAULTS and kind!="asset":raise ValueError("Unsupported component kind")
        label=string(n["label"],48)
        row={"id":key,"kind":kind,"label":label}
        if kind=="asset":
            if "params" in n:raise ValueError("Assets do not accept component parameters")
            if "asset_id" in n:
                if not isinstance(n["asset_id"],str) or not HASH.fullmatch(n["asset_id"]):raise ValueError("Invalid local asset ID")
                row["asset_id"]=n["asset_id"]
            if "asset_query" in n:row["asset_query"]=string(n["asset_query"],100)
            if "asset_id" not in row and "asset_query" not in row:raise ValueError("Asset requires explicit ID or query")
            row["size"]=pair(n.get("size",[140,120]),40,200)
        else:
            if set(n)&{"asset_id","asset_query","size"}:raise ValueError("Unexpected asset fields")
            params=deepcopy(n.get("params",{}))
            if not isinstance(params,dict):raise ValueError("Invalid component parameters")
            # Live text labels for nodes that have a label parameter.
            if "label" in DEFAULTS[kind]:
                if "label" in params and params["label"]!=label:raise ValueError("Conflicting node labels")
                params["label"]=label
            component_params(kind,params)
            row["params"]=params
        if "position" in n:row["position"]=pair(n["position"],0,1)
        out["nodes"].append(row)
    edge_ids=set()
    for e in sequence(scene["edges"],48):
        obj(e,("id","source","target","relation","evidence"),("label",))
        key=ident(e["id"]);a=ident(e["source"]);b=ident(e["target"])
        if key in edge_ids or a not in seen or b not in seen or a==b:raise ValueError("Duplicate, missing or self-referential edge")
        edge_ids.add(key)
        if e["relation"] not in RELATIONS or e["evidence"] not in EVIDENCE:raise ValueError("Invalid edge relationship or evidence status")
        out["edges"].append({"id":key,"source":a,"target":b,"relation":e["relation"],"evidence":e["evidence"],"label":string(e.get("label",""),48,True)})
    return out

def loads(raw):
    if not isinstance(raw,(str,bytes)) or len(raw)>MAX_BYTES:raise ValueError("Scene exceeds size limit")
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError("Duplicate JSON key")
            result[k]=v
        return result
    return validate(json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("Invalid JSON constant"))))

def dumps(scene):
    return json.dumps(validate(scene),ensure_ascii=False,indent=2,allow_nan=False)
