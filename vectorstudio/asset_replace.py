"""Reviewed replacement of isolated root or nested scientific objects."""
from copy import deepcopy
import math,re
from PIL import ImageChops
from .asset_svg import build_group
from .svg_document import render,tag,xml,matrix,multiply,inverse

URL=re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)")
def plan(document,key,data,*,sources=None):
    document.require_editable(key)
    node=document.nodes[key];root=document.root
    parent,_=document._scientific_siblings([key])
    if node.get("display")=="none":
        raise ValueError("Select one visible, isolated object or group")
    if root.get("data-vs-locked")=="1" or any(root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):raise ValueError("Unsupported canvas root")
    selected=set(node.iter())
    if any(n.get("data-vs-object-set") or n.get("data-vs-replaced-original") for n in selected):raise ValueError("Remove logical object-set membership first")
    ids={n.get("id") for n in selected if n.get("id")}
    for other in root.iter():
        if other in selected:continue
        for k,value in other.attrib.items():
            if (k.rsplit("}",1)[-1]=="href" and value.startswith("#") and value[1:] in ids) or ids.intersection(URL.findall(value)):
                raise ValueError("Other objects reference selected geometry or definitions")
    before=document.preview()
    box=document.visible_box(key,before)
    if box is None:raise ValueError("Selected object has no visible contribution")
    vx,vy,w,h=document.viewbox
    x,y,X,Y=box
    if (X-x)*(Y-y)>w*h*.60:raise ValueError("Selection covers too much of canvas; isolate a smaller object")
    # Fit visible asset content to the selected world-axis-aligned box.
    # Express that placement in the scientific parent's local coordinates.
    group=build_group(data,root,box,visible_fit=True)
    if parent is not root:
        local=multiply(inverse(document.parent_matrix(key)),matrix(group.get("transform")))
        if not all(math.isfinite(v) and abs(v)<1e9 for v in local):
            raise ValueError("Invalid nested replacement transform")
        group.set("transform","matrix("+" ".join(f"{v:.12g}" for v in local)+")")
    from .asset_attribution import attach
    attach(group,sources)
    if node.get("data-name"):group.set("data-name",node.get("data-name"))
    if node.get("data-vs-scientific-object"):group.set("data-vs-scientific-object","candidate")
    index=list(parent).index(node)
    # Work on a copy, retain the original hidden immediately below replacement.
    copy=deepcopy(root)
    container=copy if parent is root else next(n for n in copy.iter() if n.get("id")==parent.get("id"))
    old=container[index]
    old.set("display","none");old.set("data-vs-replaced-original","1")
    container.insert(index+1,group)
    after=render(copy)
    if before.size!=after.size:raise ValueError("Replacement changed canvas")
    # Compare all actual RGBA channels, not merely the white composite.
    diff=ImageChops.difference(before,after)
    boxes=[c.getbbox() for c in diff.split()]
    boxes=[b for b in boxes if b]
    if not boxes:raise ValueError("Replacement does not visibly change selected object")
    actual=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
    sx=before.width/w;sy=before.height/h
    allowed=(max(0,math.floor((x-vx)*sx)-2),max(0,math.floor((y-vy)*sy)-2),min(before.width,math.ceil((X-vx)*sx)+2),min(before.height,math.ceil((Y-vy)*sy)+2))
    if not(allowed[0]<=actual[0]<=actual[2]<=allowed[2] and allowed[1]<=actual[1]<=actual[3]<=allowed[3]):
        raise ValueError("Replacement alters pixels outside selected contribution; original retained")
    return {"root":copy,"before":before,"after":after,"key":group.get("id"),"source_state":xml(root),"box":box}
