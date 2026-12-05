"""Conservative local region replacement; never flatten the full document."""
from copy import deepcopy
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import numpy as np
from .engine import trace_diagram
from .svg_document import SVGDocument, NS, OBJECTS, DEFS, tag, render, xml, white

MAX_REGION_PIXELS=1_000_000

def outside_equal(a,b,box):
    if a.size!=b.size:return False
    x,y,X,Y=box
    p,q=np.asarray(a.convert("RGBA")),np.asarray(b.convert("RGBA"))
    return all(np.array_equal(p[r,c],q[r,c]) for r,c in (
        (slice(0,y),slice(None)),(slice(Y,None),slice(None)),
        (slice(y,Y),slice(0,x)),(slice(y,Y),slice(X,None))))

def replace_region(doc,original,keys,box,*,quality="fidelity",auto=False,cell_runtime=None,report=None):
    """Replace explicitly selected contiguous root objects using a source crop.

    Reject overlaps with nonuniform remaining artwork, existing text, locked
    objects, references to deleted IDs, or any change outside the region.
    """
    keys=list(dict.fromkeys(keys))
    if not keys:raise ValueError("Select the root objects to replace")
    if len(box)!=4 or any(type(v) is not int for v in box):
        raise ValueError("Use integer original-image pixel coordinates x0,y0,x1,y1")
    x,y,X,Y=box;w,h=X-x,Y-y
    if not (0<=x<X<=original.width and 0<=y<Y<=original.height and w>=16 and h>=16 and w*h<=MAX_REGION_PIXELS):
        raise ValueError("Region must be inside source, at least 16x16 and at most 1 megapixel")
    before=doc.preview()
    if before.size!=original.size or doc.viewbox!=(0.,0.,float(original.width),float(original.height)):
        raise ValueError("Region editing requires a one-to-one source pixel canvas")
    if doc.root.get("transform") or doc.root.get("style"):
        raise ValueError("Unsupported root transform/style")
    nodes=[doc.nodes[k] for k in keys]
    for key,node in zip(keys,nodes):
        doc.require_editable(key)
        if doc.parents[node] is not doc.root:
            raise ValueError("Select root-level objects or whole groups, not nested children")
        if any(tag(c)=="text" for c in node.iter()):
            raise ValueError("Existing editable text cannot be removed by region tracing")
    siblings=list(doc.root);idx=sorted(siblings.index(node) for node in nodes)
    if idx!=list(range(idx[0],idx[-1]+1)):
        raise ValueError("Select contiguous root-level objects")
    removed={n.get("id") for node in nodes for n in node.iter() if n.get("id")}
    for node in doc.root.iter():
        if node.get("id") in removed:continue
        for value in node.attrib.values():
            if any(re.search(r"#"+re.escape(k)+r"(?![\w.-])",value) for k in removed):
                raise ValueError("Selected object has external SVG references")
    remaining=deepcopy(doc.root)
    for node in list(remaining):
        if node.get("id") in keys:remaining.remove(node)
    bg=render(remaining)
    if not outside_equal(before,bg,box):
        raise ValueError("Selected artwork extends outside the repair region")
    # Conservative: no visible nonuniform unselected artwork may be covered.
    arr=np.asarray(bg.crop(box).convert("RGBA"))
    if np.any(arr!=arr[0,0]):
        raise ValueError("Region overlaps other visible artwork; isolate the selected region first")
    for key,node in doc.nodes.items():
        if tag(node)=="text":
            bounds=doc.visible_box(key,before)
            if bounds and bounds[0]<X and bounds[2]>x and bounds[1]<Y and bounds[3]>y:
                raise ValueError("Region overlaps existing editable text")
    from .fusion import metrics,reconstruct
    before_loss=metrics(original.crop(box),before.crop(box))["visual_loss"] if auto else None
    selection=None
    with TemporaryDirectory(prefix="vs-region-") as tmp:
        path=Path(tmp);png=path/"crop.png";svg=path/"patch.svg"
        original.crop(box).save(png)
        if auto:selection=reconstruct(png,svg,cell_runtime=cell_runtime)["fusion"]
        else:trace_diagram(png,svg,quality=quality)
        patch=SVGDocument(svg)
    if patch.viewbox!=(0.,0.,float(w),float(h)):
        raise ValueError("Patch canvas differs")
    if any(k not in {"viewBox","width","height","version","id","preserveAspectRatio"} and not k.startswith("data-") for k in patch.root.attrib):
        raise ValueError("Unsupported patch root attributes")
    existing={node.get("id") for node in doc.root.iter() if node.get("id")}
    serial=0
    def fresh():
        nonlocal serial
        while True:
            serial+=1;k=f"vs-region-{serial}"
            if k not in existing:existing.add(k);return k
    group_id=fresh()
    mapping={node.get("id"):fresh() for node in patch.root.iter() if node is not patch.root and node.get("id")}
    for node in patch.root.iter():
        if node is patch.root:continue
        for k,v in list(node.attrib.items()):
            if k=="id":node.set(k,mapping[v]);continue
            if k.rsplit("}",1)[-1]=="href":
                if not v.startswith("#") or v[1:] not in mapping:raise ValueError("Invalid patch reference")
                node.set(k,"#"+mapping[v[1:]])
            elif "url(" in v:
                def sub(match):
                    key=match.group(1)
                    if key not in mapping:raise ValueError("Unresolved patch reference")
                    return "url(#"+mapping[key]+")"
                node.set(k,re.sub(r"url\(\s*#([^\s)]+)\s*\)",sub,v))
    group=ET.Element("{"+NS+"}g",{"id":group_id,"transform":f"translate({x} {y})"})
    for child in list(patch.root):
        if tag(child) not in OBJECTS|DEFS:raise ValueError("Unsupported patch root child")
        group.append(child)
    after_loss=None
    def action():
        nonlocal after_loss
        for node in nodes:doc.root.remove(node)
        doc.root.insert(idx[0],group)
        after=render(doc.root)
        if not outside_equal(before,after,box):
            raise ValueError("Patch changes pixels outside approved region")
        if auto:
            after_loss=metrics(original.crop(box),after.crop(box))["visual_loss"]
            if after_loss>=before_loss-0.000001:
                raise ValueError("Auto repair did not improve the visual loss; original vector objects retained")
    doc.change(action)
    if report is not None:report.update({"before_loss":before_loss,"after_loss":after_loss,"fusion":selection,"outside_pixels_equal":True,"human_review_required":True})
    return group_id
