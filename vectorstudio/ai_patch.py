"""V3.5.8 restricted proposal edits with optimistic scene revision checks.

Changes apply to a scene copy, never to an existing manually edited SVG.
"""
import hashlib,json
from copy import deepcopy
from .ai_scene import validate,dumps,obj,sequence,ident

def revision(scene):return hashlib.sha256(dumps(scene).encode("utf-8")).hexdigest()

def apply(scene,patch):
    current=validate(scene)
    obj(patch,("base_revision","operations"))
    if patch["base_revision"]!=revision(current):raise ValueError("Scene revision changed; create a new proposal")
    out=deepcopy(current)
    for op in sequence(patch["operations"],32,1):
        if not isinstance(op,dict):raise ValueError("Invalid patch")
        kind=op.get("op")
        if kind=="palette":
            obj(op,("op","value"));out["palette"]=op["value"];continue
        if kind in ("label","position","params"):
            obj(op,("op","id","value"))
            key=ident(op["id"])
            node=next((n for n in out["nodes"] if n["id"]==key),None)
            if node is None:raise ValueError("Unknown node")
            if kind=="label":
                node["label"]=op["value"]
                if "label" in node.get("params",{}):node["params"]["label"]=op["value"]
            elif kind=="position":node["position"]=op["value"]
            else:
                if node["kind"]=="asset" or not isinstance(op["value"],dict):raise ValueError("Unsupported parameter edit")
                if "label" in op["value"]:raise ValueError("Use label operation")
                node["params"].update(op["value"])
        elif kind=="edge":
            obj(op,("op","id","value"))
            edge=next((e for e in out["edges"] if e["id"]==ident(op["id"])),None)
            if edge is None or not isinstance(op["value"],dict) or set(op["value"])-{"relation","evidence","label"}:raise ValueError("Unsupported edge edit")
            edge.update(op["value"])
        else:raise ValueError("Unsupported patch operation")
    return validate(out)

def proposal_from_instruction(scene,text,*,provider,model,endpoint=None,key_env=None,consent=False,timeout=60):
    """No implicit send of scene content; explicit opt-in covers scene + instruction."""
    if consent is not True:raise ValueError("Explicit consent required for transmitting scene and edit instruction")
    if not isinstance(text,str) or not text.strip() or len(text)>4000:raise ValueError("Invalid edit instruction")
    # Provider transport reused; it returns a validated full scene proposal.
    # Limit changed fields by reconstructing a restricted patch and rejecting
    # all unsupported additions/removals or topology changes.
    from .ai_provider import propose
    original=validate(scene)
    edited=propose("Revise this drawing specification only as requested. Preserve IDs, kinds, topology, titles and other unmentioned fields.\n"+dumps(original)+"\nEdit instruction:\n"+text,provider=provider,model=model,mode=original["mode"],endpoint=endpoint,key_env=key_env,consent=True,timeout=timeout)
    if any(original[k]!=edited[k] for k in ("version","mode","title","note")):raise ValueError("Provider changed immutable scene fields")
    if [n["id"] for n in original["nodes"]]!=[n["id"] for n in edited["nodes"]] or [e["id"] for e in original["edges"]]!=[e["id"] for e in edited["edges"]]:raise ValueError("Provider changed scene topology")
    operations=[]
    if original["palette"]!=edited["palette"]:operations.append({"op":"palette","value":edited["palette"]})
    for a,b in zip(original["nodes"],edited["nodes"]):
        if a["kind"]!=b["kind"] or a["kind"]=="asset":raise ValueError("Provider edit of assets or kinds is unsupported")
        if a["label"]!=b["label"]:operations.append({"op":"label","id":a["id"],"value":b["label"]})
        if a.get("position")!=b.get("position"):
            if "position" not in b:raise ValueError("Provider removed position")
            operations.append({"op":"position","id":a["id"],"value":b["position"]})
        changes={k:v for k,v in b["params"].items() if k!="label" and a["params"].get(k)!=v}
        if set(a["params"])-set(b["params"]):raise ValueError("Provider removed explicit parameters")
        if changes:operations.append({"op":"params","id":a["id"],"value":changes})
    for a,b in zip(original["edges"],edited["edges"]):
        if (a["source"],a["target"])!=(b["source"],b["target"]):raise ValueError("Provider changed edge endpoints")
        changes={k:b[k] for k in ("relation","evidence","label") if a[k]!=b[k]}
        if changes:operations.append({"op":"edge","id":a["id"],"value":changes})
    if not operations:raise ValueError("No supported edits proposed")
    patch={"base_revision":revision(original),"operations":operations}
    apply(original,patch)
    return patch
