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
    members = doc._root_selection(keys)
    ids = {n.get("id") for n in members for n in n.iter()}
    for set_name, set_keys in doc.object_sets().items():
        if ids.intersection(set_keys) and not set(set_keys) <= ids:
            raise ValueError("Select the complete named set first")
    before = doc.preview()
    positions = [list(doc.root).index(n) for n in members]
    occupied = {n.get("id") for n in doc.root.iter()}
    serial = 1
    while f"vs-science-{serial}" in occupied:
        serial += 1
    key = f"vs-science-{serial}"
    accepted = None
    for pos in sorted(set((positions[0], positions[-1], positions[len(positions)//2]))):
        candidate = deepcopy(doc.root)
        children = list(candidate)
        group = ET.Element("{"+NS+"}g", {"id": key, "data-name": name,
                                          "data-vs-scientific-object": "reviewed"})
        for idx in positions:
            child = children[idx]
            candidate.remove(child)
            for node in child.iter():
                node.attrib.pop("data-vs-object-set", None)
            group.append(child)
        candidate.insert(pos - sum(i < pos for i in positions), group)
        after = render(candidate)
        if after.size == before.size and after.tobytes() == before.tobytes():
            accepted = candidate
            break
    if accepted is None:
        raise ValueError("Grouping changes paint order; keep the logical set or review overlaps")
    doc.change(lambda: setattr(doc, "root", accepted))
    return key


def export_selection(doc, keys, destination):
    """Export reviewed root selection on a tight transparent viewport.

    Keep definitions, reject invalid references and raster content, never
    overwrite existing files. Do not infer occluded or missing anatomy.
    """
    selected = set(doc._root_selection(keys))
    ids = {node.get("id") for root in selected for node in root.iter()}
    for members in doc.object_sets().values():
        if ids.intersection(members) and not set(members) <= ids:
            raise ValueError("Select the complete named set first")
    root = deepcopy(doc.root)
    for old, new in zip(list(doc.root), list(root)):
        if old not in selected and tag(old) not in DEFS:
            root.remove(new)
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
