"""Bind a reviewed, locally stored illustration to an existing scene node.

Never alter its label, relationship, evidence status, or other scene nodes.
The original scene remains available; imported asset connectors are static.
"""
from copy import deepcopy
from .ai_scene import validate
from .ai_patch import revision
from .image_svg import art_prompt

def brief(scene,node_id,visual_description):
    scene=validate(scene)
    node=next((n for n in scene["nodes"] if n["id"]==node_id),None)
    if node is None:raise ValueError("Unknown scene node")
    # Do not send the entire scientific scene to the image API.
    return art_prompt("Isolated illustration for "+node["label"]+". "+visual_description,purpose="asset")

def bind(scene,node_id,library,asset_id,*,base_revision,size=(140,120)):
    old=validate(scene)
    if revision(old)!=base_revision:raise ValueError("Scene changed since illustration review")
    library.get(asset_id)
    if not library.sources(asset_id):raise ValueError("Asset has no source record")
    result=deepcopy(old)
    for i,node in enumerate(result["nodes"]):
        if node["id"]!=node_id:continue
        replacement={"id":node["id"],"kind":"asset","label":node["label"],"asset_id":asset_id,"size":list(size)}
        if "position" in node:replacement["position"]=node["position"]
        result["nodes"][i]=replacement
        return validate(result)
    raise ValueError("Unknown scene node")
