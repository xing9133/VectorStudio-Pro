"""Reviewed object-level selection and exact painter-order promotion.

No semantic completeness is inferred from visual equality. Unsupported
overlaps are rejected rather than silently changing the source.
"""
from copy import deepcopy
from pathlib import Path
import math
import os
import tempfile
from xml.etree import ElementTree as ET
from .svg_document import NS, DEFS, tag, xml, render
from .cell_engine import safe_svg
from ._free_svg.validate_vector_svg import audit_svg


def pick_units(doc, hits, *, deep=False):
    """Treat named sets as a single canvas target; deep mode edits paths."""
    sets = doc.object_sets()
    result = []
    seen = set()
    for key in hits:
        if key not in doc.nodes:
            continue
        node = doc.nodes[key]
        name = node.get("data-vs-object-set")
        unit = tuple(sets[name]) if name and not deep else (key,)
        if unit not in seen:
            result.append(unit)
            seen.add(unit)
    return result


def confirm(doc, keys, name):
    """Make reviewed root members one real SVG group, only if pixel exact."""
    name = name.strip()
    if not 1 <= len(name) <= 80 or any(ord(c) < 32 for c in name):
        raise ValueError("Enter a valid object name")
    parent,members = doc._scientific_siblings(keys)
    ids = {child.get("id") for member in members for child in member.iter()}
    for set_name, set_keys in doc.object_sets().items():
        if ids.intersection(set_keys) and not set(set_keys) <= ids:
            raise ValueError("Select the complete named set first")
    before = doc.preview()
    positions = [list(parent).index(n) for n in members]
    occupied = {n.get("id") for n in doc.root.iter()}
    serial = 1
    while f"vs-science-{serial}" in occupied:
        serial += 1
    key = f"vs-science-{serial}"
    accepted = None
    for pos in sorted(set((positions[0], positions[-1], positions[len(positions)//2]))):
        candidate = deepcopy(doc.root)
        container=candidate if parent is doc.root else next(n for n in candidate.iter() if n.get("id")==parent.get("id"))
        children = list(container)
        group = ET.Element("{"+NS+"}g", {"id": key, "data-name": name,
                                          "data-vs-scientific-object": "reviewed"})
        for idx in positions:
            child = children[idx]
            container.remove(child)
            for node in child.iter():
                node.attrib.pop("data-vs-object-set", None)
            group.append(child)
        container.insert(pos - sum(i < pos for i in positions), group)
        after = render(candidate)
        if after.size == before.size and after.tobytes() == before.tobytes():
            accepted = candidate
            break
    if accepted is None:
        raise ValueError("Grouping changes paint order; keep the logical set or review overlaps")
    def action():
        doc.root=accepted
        doc._index()
        from .bio_links import sync
        sync(doc)
        if render(doc.root).tobytes()!=before.tobytes():
            raise ValueError("Dynamic links changed rendering")
    doc.change(action)
    return key


def export_selection(doc, keys, destination):
    """Export reviewed root selection on a tight transparent viewport.

    Keep definitions, reject invalid references and raster content, never
    overwrite existing files. Do not infer occluded or missing anatomy.
    """
    parent,members = doc._scientific_siblings(keys)
    selected = set(members)
    ids = {node.get("id") for root in selected for node in root.iter()}
    for members in doc.object_sets().values():
        if ids.intersection(members) and not set(members) <= ids:
            raise ValueError("Select the complete named set first")
    # Keep the ancestor chain and its local definitions/transforms, but
    # omit all unselected sibling geometry. This preserves world coordinates.
    chain=set()
    p=parent
    while p is not doc.root:
        chain.add(p)
        p=doc.parents[p]
    root = deepcopy(doc.root)
    def prune(old,new):
        for child,clone in zip(list(old),list(new)):
            if child in selected or tag(child) in DEFS:continue
            if child in chain:prune(child,clone)
            else:new.remove(clone)
    prune(doc.root,root)
    image = render(root)
    box = image.getchannel("A").getbbox()
    if not box:
        raise ValueError("No visible selected geometry")
    x,y,w,h = doc.viewbox
    if not math.isclose(w/image.width,h/image.height,rel_tol=1e-6):
        raise ValueError("Nonuniform viewport: export the full SVG instead")
    a,b,c,d = box
    # One pixel of transparent padding protects anti-aliased edges.
    a-=1; b-=1; c+=1; d+=1
    scale = w/image.width
    values = (x+a*scale,y+b*scale,(c-a)*scale,(d-b)*scale)
    root.set("viewBox"," ".join(f"{v:.12g}" for v in values))
    root.set("width",str(c-a));root.set("height",str(d-b))
    p = Path(destination).absolute()
    if p.suffix.lower() != ".svg" or p.exists() or p.is_symlink():
        raise ValueError("Choose a new SVG path (no overwrite)")
    with tempfile.TemporaryDirectory(prefix=".vs-object-",dir=p.parent) as tmp:
        staged = Path(tmp)/"object.svg"
        staged.write_bytes(xml(root))
        safe_svg(staged)
        report = audit_svg(staged,strict_ids=True,allow_raster=False)
        if report["status"] != "PASS":
            raise ValueError("Selected object failed SVG audit: "+str(report["errors"]))
        # Require the cropped export to match the isolated native render.
        expected = image.crop((a,b,c,d))
        actual = render(root)
        if actual.size != expected.size or actual.tobytes() != expected.tobytes():
            raise ValueError("Crop changes rendering; object export not written")
        os.link(staged,p)
    return p


def _neutral_graphics_copy(doc):
    """Unwrap only the known neutral Graphics container on a trial copy."""
    from .semantic_regions import refs, same
    from .svg_document import SVGDocument
    root = deepcopy(doc.root)
    used = refs(root)
    for node in list(root):
        if (tag(node) == "g" and node.get("data-name") == "Graphics"
            and node.get("id","").startswith("vs-graphics-layer")
            and not (set(node.attrib)-{"id","data-name","data-structure-kind"})
            and node.get("id") not in used
            and all(tag(child) not in DEFS for child in node)):
            pos = list(root).index(node)
            root.remove(node)
            for offset,child in enumerate(list(node)):
                root.insert(pos+offset,child)
    if not same(doc.preview(),render(root)):
        raise ValueError("Graphics wrapper cannot be safely flattened")
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"trial.svg"
        p.write_bytes(xml(root))
        return SVGDocument(p)


def propose_contour(doc, points, name, *, enhanced=True, deep_scan=True, region_id="editor-object"):
    """Plan on a copy of the current document; no mutation before review."""
    from .semantic_regions import plan_items, reviewed, same
    from PIL import Image, ImageDraw
    import numpy as np
    name=name.strip()
    if not 1<=len(name)<=80 or any(ord(c)<32 for c in name):
        raise ValueError("Invalid object name")
    before=doc.preview()
    if tuple(doc.viewbox)!=(0,0,*before.size):
        raise ValueError("Native registered viewport required")
    w,h=before.size
    polygon=[[max(0,min(w-1,round(x))),max(0,min(h-1,round(y)))] for x,y in points]
    polygon=[p for i,p in enumerate(polygon) if i==0 or p!=polygon[i-1]]
    if len(polygon)>1 and polygon[0]==polygon[-1]:polygon.pop()
    trial=_neutral_graphics_copy(doc)
    items=reviewed([{"id":region_id,"label":name,"polygon":polygon}],before.size)
    root,report=plan_items(trial,items,precise_masks=True)
    row=report["regions"][0]
    baseline_pixels=row.get("visible_pixels",0)
    local_rows=[]
    deep_rows=[]
    if enhanced:
        # Try increasingly local ownership without sacrificing the existing
        # conservative candidate. Coverage is diagnostic, not semantic truth.
        for cuts in (False,True):
            candidate,rr=plan_items(trial,items,precise_masks=True,local_components=True,exact_cuts=cuts)
            alt=rr["regions"][0];local_rows.append(dict(alt))
            if alt.get("visible_pixels",0)>row.get("visible_pixels",0) and alt["status"]=="partial_group":
                root,row=candidate,alt
    ordinary_pixels=row.get("visible_pixels",0)
    # Reuse the SAM deep-search strategy for the same reviewed polygon.
    # Never increase the mask or relax exact painter-order/outside-mask proof.
    if enhanced and deep_scan and row.get("visible_mask_coverage",0)<.85 and any(r.get("footprint_budget_skips",0)>0 for r in local_rows):
        for cuts in (False,True):
            candidate,rr=plan_items(trial,items,precise_masks=True,local_components=True,exact_cuts=cuts,footprint_limit=1000)
            alt=rr["regions"][0];deep_rows.append(dict(alt))
            if alt.get("visible_pixels",0)>row.get("visible_pixels",0) and alt["status"]=="partial_group":
                root,row=candidate,alt
    row["ordinary_enhanced_visible_pixels"]=ordinary_pixels
    row["deep_scan_attempted"]=bool(deep_rows)
    row["deep_scan_trials"]=[{"status":r["status"],"visible_pixels":r.get("visible_pixels",0),"footprint_tests":r.get("footprint_tests",0),"exact_cuts_accepted":r.get("exact_cuts_accepted",0)} for r in deep_rows]
    row["baseline_visible_pixels"]=baseline_pixels
    row["enhanced_visible_pixels"]=row.get("visible_pixels",0)
    row["semantic_completeness_verified"]=False
    result={"state":xml(doc.root),"root":root,"report":row,"before":before}
    if row["status"]!="partial_group":return result
    key=row["group_id"]
    group=next(n for n in root if n.get("id")==key)
    group.set("data-vs-scientific-object","candidate")
    isolated=deepcopy(root)
    for node in list(isolated):
        if node.get("id")!=key and tag(node) not in DEFS:
            isolated.remove(node)
    removed=deepcopy(root)
    removed.remove(next(n for n in removed if n.get("id")==key))
    result["isolated"]=render(isolated)
    result["removed"]=render(removed)
    # Diagnostic overlay: pixels inside the user contour that did not change
    # when the candidate was removed. This is NOT a segmentation error mask.
    mask=items[0][1]
    changed=np.any(np.asarray(before)!=np.asarray(result["removed"]),axis=2)
    unchanged=mask&~changed
    overlay=Image.new("RGBA",before.size,(0,0,0,0))
    rgba=np.zeros((*mask.shape,4),dtype=np.uint8)
    rgba[unchanged]=(255,120,0,170)
    overlay=Image.fromarray(rgba,"RGBA")
    result["coverage_review"]=Image.alpha_composite(before.convert("RGBA"),overlay)
    draw=ImageDraw.Draw(result["coverage_review"]);pts=[tuple(p) for p in polygon]
    draw.line(pts+[pts[0]],fill="#276ac0",width=1)
    box=result["isolated"].getchannel("A").getbbox()
    if box is None or not same(before,render(root)):
        raise ValueError("Object preview failed")
    xs,ys=zip(*polygon)
    result["box"]=(max(0,min(box[0],min(xs))-8),max(0,min(box[1],min(ys))-8),
                   min(w,max(box[2],max(xs)+1)+8),min(h,max(box[3],max(ys)+1)+8))
    return result


def apply_contour(doc, proposal, *, confirmed=False):
    """Apply only the exact reviewed candidate to the unchanged document."""
    from .semantic_regions import same
    if confirmed is not True:
        raise ValueError("Explicit candidate review required")
    if proposal["state"]!=xml(doc.root):
        raise ValueError("Stale proposal; current document changed")
    row=proposal["report"]
    if row["status"]!="partial_group":
        raise ValueError("No independent candidate")
    root=deepcopy(proposal["root"])
    before=doc.preview()
    if not same(before,render(root)):
        raise ValueError("Candidate changes rendering")
    def action():
        doc.root=root
        doc._index()
        from .bio_links import sync
        sync(doc)
        if not same(before,render(doc.root)):
            raise ValueError("Dynamic links changed rendering")
    doc.change(action)
    return row["group_id"]


# Only known inert editor fields are removed for the AssetHub interchange.
# Unexpected data attributes are rejected by the standard asset normalizer.
_LIBRARY_FIELDS={"data-name","data-structure-kind","data-vs-scientific-object",
                 "data-vs-object-set","data-vs-locked","data-vs-asset",
                 "data-vs-attribution","data-vs-replaced-original"}


def collect_selection(doc, keys, library, name, *, category="个人科研对象", tags="",
                      provenance, license, confirmed=False):
    """Save audited native geometry to the local AssetHub, retaining source records."""
    from .asset_attribution import collect, validated
    from .asset_svg import normalize
    from .svg_document import SVGDocument
    from .bio_links import is_link
    if confirmed is not True:
        raise ValueError("Confirm source rights before collecting")
    name=name.strip()
    if not name:raise ValueError("Enter an asset name")
    supplied=validated([{"provenance":provenance,"license":license}])
    with tempfile.TemporaryDirectory(prefix=".vs-collect-") as tmp:
        p=Path(tmp)/"object.svg"
        export_selection(doc,keys,p)
        isolated=SVGDocument(p)
        if any(is_link(n) for n in isolated.root.iter()):
            raise ValueError("Detach dynamic connectors before collecting")
        sources=list(supplied)
        for item in collect(isolated,library):
            for row in item["sources"]:
                if row not in sources:sources.append(row)
            if item["unresolved_instances"]:
                row={"provenance":"Existing asset "+item["sha256"],"license":"Unknown; user must verify"}
                if row not in sources:sources.append(row)
        sources=validated(sources)
        for n in isolated.root.iter():
            for k in _LIBRARY_FIELDS:n.attrib.pop(k,None)
        data=xml(isolated.root)
        # Verify the ordinary importer accepts the native vector subset before writing.
        normalized,_=normalize(data)
        key,new=library.add(normalized,name,category,tags,
                            supplied[0]["provenance"],supplied[0]["license"])
        # Preserve old names/tags on deduplicated assets; add all provenance records.
        with library.connect() as conn:
            for row in sources:
                conn.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?)",
                             (key,row["provenance"],row["license"]))
            conn.execute("UPDATE assets SET favorite=1 WHERE id=?",(key,))
        return {"id":key,"new":new,"sources":len(sources)}


def propose_batch(doc, regions, *, enhanced=True):
    """Plan disjoint objects sequentially on one copy; retain unresolved rows."""
    from .semantic_regions import reviewed, same
    from .svg_document import SVGDocument
    import numpy as np
    before=doc.preview()
    items=reviewed(regions,before.size)
    protected={n.get("id"):xml(n) for n in doc.root.iter()
               if n.get("id") and (tag(n)=="text" or n.get("data-vs-scientific-object"))}
    root=deepcopy(doc.root);rows=[]
    with tempfile.TemporaryDirectory(prefix=".vs-batch-") as tmp:
        p=Path(tmp)/"trial.svg"
        for r,mask,box in items:
            p.write_bytes(xml(root));trial=SVGDocument(p)
            proposal=propose_contour(trial,r["polygon"],r["label"],enhanced=enhanced,region_id=r["id"])
            row=dict(proposal["report"])
            if row["status"]=="partial_group":
                candidate=proposal["root"]
                by_id={n.get("id"):n for n in candidate.iter() if n.get("id")}
                if any(k not in by_id or xml(by_id[k])!=v for k,v in protected.items()):
                    row={"id":r["id"],"label":r["label"],"status":"unresolved","reason":"would modify protected text or object"}
                else:
                    root=candidate
                    key=row["group_id"];protected[key]=xml(by_id[key])
            rows.append(row)
    # Verify each final object alone can be removed without changing pixels
    # outside its own mask, and earlier objects did not lose their geometry.
    for row,(_,mask,_) in zip(rows,items):
        if row["status"]!="partial_group":continue
        removed=deepcopy(root)
        removed.remove(next(n for n in removed if n.get("id")==row["group_id"]))
        delta=np.any(np.asarray(before)!=np.asarray(render(removed)),axis=2)
        if not delta.any() or (delta&~mask).any():
            raise ValueError("Final batch object changes pixels outside its contour")
        row["final_visible_pixels"]=int(delta.sum())
        row["final_outside_changed_pixels"]=0
    if not same(before,render(root)):raise ValueError("Batch changed original pixels")
    return {"state":xml(doc.root),"root":root,"before":before,"rows":rows}


def apply_batch(doc, proposal, *, confirmed=False):
    from .semantic_regions import same
    if confirmed is not True or xml(doc.root)!=proposal["state"]:
        raise ValueError("Review the unchanged batch proposal first")
    keys=[r["group_id"] for r in proposal["rows"] if r["status"]=="partial_group"]
    if not keys:raise ValueError("No independent candidates")
    root=deepcopy(proposal["root"])
    if not same(doc.preview(),render(root)):raise ValueError("Batch preview changed")
    def action():
        doc.root=root;doc._index()
        from .bio_links import sync
        sync(doc)
        if not same(proposal["before"],render(doc.root)):raise ValueError("Batch link sync changed pixels")
    doc.change(action)
    return keys
