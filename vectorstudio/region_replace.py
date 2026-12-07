"""Reviewed native in-place replacement at original pixel coordinates.

Cut only selected old root objects with an inverse native clip. Unselected
geometry is retained, not guessed or reconstructed; visible protected text
and other scientific groups may not intersect the replacement mask.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET
import numpy as np
from PIL import Image
from .svg_document import NS,OBJECTS,tag,xml,render,white
from .asset_svg import build_group
from .semantic_regions import refs
from .region_first import validate_box,mask_path

S="{"+NS+"}"
def _delta(a,b):
    return np.any(np.asarray(a)!=np.asarray(b),axis=2)

def propose(doc,original,keys,result):
    before=doc.preview();W,H=before.size
    if original.size!=before.size or tuple(doc.viewbox)!=(0,0,W,H):raise ValueError("Original and SVG must share exact pixel coordinates")
    if set(doc.root.attrib)-{"viewBox","width","height","version","id","preserveAspectRatio"}:raise ValueError("Unsupported canvas presentation")
    box=validate_box(original,tuple(result["report"]["source_box"]));x,y,X,Y=box
    ref=result["reference"].convert("RGBA")
    if ref.size!=(X-x,Y-y) or result["preview"].size!=ref.size:raise ValueError("Region result registration mismatch")
    rgba=np.asarray(ref);local=rgba[:,:,3]==255
    if local.sum()<16 or not np.isin(rgba[:,:,3],[0,255]).all():raise ValueError("Expected reviewed binary foreground")
    src=np.asarray(white(original.crop(box)))
    if not np.array_equal(src[local],rgba[:,:,:3][local]):raise ValueError("Region result belongs to a different source")
    allowed=np.zeros((H,W),bool);allowed[y:Y,x:X]=local
    if allowed.mean()>.4:raise ValueError("Select a smaller replacement region")
    keys=list(dict.fromkeys(keys))
    if not 1<=len(keys)<=500:raise ValueError("Select 1–500 old root objects")
    parent,nodes=doc._scientific_siblings(keys)
    if parent is not doc.root:raise ValueError("Select root paths or a whole root object")
    used=refs(doc.root)
    for n in nodes:
        if tag(n) not in OBJECTS-{"text","use"} or n.get("display")=="none":raise ValueError("Select visible old geometry, not text")
        for q in n.iter():
            if tag(q)=="text" or q.get("id") in used or any(q.get(k) for k in ("data-vs-object-set","data-vs-replaced-original","data-vs-link-start","data-vs-link-end","data-vs-asset")):
                raise ValueError("Selected object contains protected or referenced geometry")
    root=deepcopy(doc.root);selected=set(keys)
    # Conservatively protect visible native text and other named objects. Use
    # the removal footprint, not the primitive's bounding rectangle.
    protected=[]
    for n in doc.root:
        if n.get("id") in selected:continue
        if any(tag(q)=="text" or q.get("data-vs-scientific-object") for q in n.iter()):
            protected.append(n)
    if len(protected)>100:raise ValueError("Too many protected root objects for this review")
    for n in protected:
        probe=deepcopy(doc.root);probe.remove(list(probe)[list(doc.root).index(n)])
        if (_delta(before,render(probe))&allowed).any():raise ValueError("Replacement overlaps visible native text or another scientific object")
    taken={n.get("id") for n in root.iter() if n.get("id")}
    def fresh(prefix):
        i=1
        while f"{prefix}{i}" in taken:i+=1
        k=f"{prefix}{i}";taken.add(k);return k
    defs=ET.SubElement(root,S+"defs")
    clipid=fresh("vs-region-keep-")
    clip=ET.SubElement(defs,S+"clipPath",{"id":clipid,"clipPathUnits":"userSpaceOnUse"})
    ET.SubElement(clip,S+"path",{"id":fresh("vs-region-keep-path-"),"d":mask_path(~allowed)})
    # One wrapper per original node preserves original painter order even for
    # non-contiguous selected paths. Old geometry is retained outside mask.
    last=None
    for n in list(root):
        if n.get("id") not in selected:continue
        i=list(root).index(n);root.remove(n)
        wrapper=ET.Element(S+"g",{"id":fresh("vs-region-residue-"),"data-name":"Old geometry outside region","clip-path":"url(#"+clipid+")","data-vs-locked":"1"})
        wrapper.append(n);root.insert(i,wrapper);last=wrapper
    cleared=render(root)
    removed=_delta(before,cleared)
    if not removed.any() or (removed&~allowed).any():raise ValueError("No visible old geometry cleared or clearing exceeds mask")
    # The internal Cell trace carries non-paint classification metadata.
    # Strip only these known inert fields, never arbitrary SVG attributes.
    # The external asset normalizer and exact registration proof stay strict.
    asset=ET.fromstring(result["svg"])
    for n in asset.iter():
        for k in ("data-vs-scientific-object","data-structure-kind","data-name"):
            n.attrib.pop(k,None)
    group=build_group(xml(asset),root,box,visible_fit=False)
    group.set("data-vs-scientific-object","candidate");group.set("data-name","Region-first replacement")
    # Verify registered local preview exactly, before composing with existing art.
    standalone=ET.Element(root.tag,dict(root.attrib));standalone.append(deepcopy(group))
    expected=Image.new("RGBA",(W,H));expected.paste(result["preview"],(x,y))
    if render(standalone).tobytes()!=expected.tobytes():raise ValueError("Inserted SVG differs from local preview at original coordinates")
    root.insert(list(root).index(last)+1,group)
    after=render(root);changed=_delta(before,after)
    if (changed&~allowed).any():raise ValueError("Replacement changes pixels outside reviewed mask")
    return {"root":root,"state":xml(doc.root),"before":before,"cleared":cleared,"after":after,"key":group.get("id"),"box":box,
            "outside_changed_pixels":0,"cleared_pixels":int(removed.sum()),"changed_pixels":int(changed.sum()),
            "selected_old_objects":len(nodes),"protected_root_objects":len(protected),
            "semantic_completeness_verified":False,"hidden_background_reconstructed":False}

def apply(doc,proposal,*,confirmed=False):
    if confirmed is not True or proposal["state"]!=xml(doc.root):raise ValueError("Review current replacement first")
    def action():
        doc.root=deepcopy(proposal["root"]);doc._index()
        from .bio_links import sync
        sync(doc)
        if render(doc.root).tobytes()!=proposal["after"].tobytes():raise ValueError("Replacement preview changed")
    doc.change(action)
    return proposal["key"]
