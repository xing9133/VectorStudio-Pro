"""Keep the visible interiors of opaque generated faces independently editable."""
import io
import math
import re
import xml.etree.ElementTree as ET
from collections import defaultdict

import numpy as np
import pathops
import resvg_py
from fontTools.misc.transform import Identity
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from fontTools.svgLib.path.shapes import PathBuilder
from PIL import Image

from .svg_metadata import EDIT_FACE_COUNT


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def _transform(text):
    """The tracer emits translate, rotate, scale and matrix in user space."""
    result = Identity
    while text.strip():
        match = re.match(r"\s*(\w+)\(([^()]*)\)[\s,]*", text)
        if not match:
            raise ValueError("Unsupported SVG transform")
        op, params = match.groups()
        args = [float(v) for v in re.split(r"[\s,]+", params.strip())]
        if op == "translate" and len(args) in (1, 2):
            result = result.translate(*args)
        elif op == "rotate" and len(args) in (1, 3):
            x, y = args[1:] or (0, 0)
            result = result.translate(x, y).rotate(math.radians(args[0])).translate(-x, -y)
        elif op == "scale" and len(args) in (1, 2):
            result = result.scale(*args)
        elif op == "matrix" and len(args) == 6:
            result = result.transform(args)
        else:
            raise ValueError("Unsupported SVG transform")
        text = text[match.end():]
    return result


def _geometry(node, transform, rule):
    tag = _tag(node)
    if tag == "path":
        data = node.get("d", "")
    else:
        shape = ET.Element(tag, {k: v for k, v in node.attrib.items() if k != "transform"})
        builder = PathBuilder()
        if not builder.add_path_from_element(shape):
            raise ValueError("Unsupported generated shape")
        data = builder.paths[0]
    geometry = pathops.Path()
    parse_path(" ".join(data.split()), geometry.getPen())
    if rule == "evenodd":
        geometry.fillType = pathops.FillType.EVEN_ODD
    return geometry if transform == Identity else geometry.transform(*transform)


def _faces(parent, transform=Identity, fill="black", rule="nonzero"):
    for node in parent:
        tag = _tag(node)
        paint = node.get("fill", fill)
        winding = node.get("fill-rule", rule)
        if tag in ("defs", "clipPath", "metadata", "title", "desc"):
            continue
        if tag == "g" and paint == "none" and all(n.get("fill", "none") == "none" for n in node):
            continue  # Shared seam strokes have no filled interior.
        if any(node.get(attr) for attr in ("mask", "clip-path", "filter", "style")):
            raise ValueError("Composited artwork")
        if float(node.get("opacity", 1)) != 1 or float(node.get("fill-opacity", 1)) != 1:
            raise ValueError("Translucent artwork")
        matrix = transform.transform(_transform(node.get("transform", "")))
        if tag == "g":
            yield from _faces(node, matrix, paint, winding)
        elif paint != "none":
            if not re.fullmatch("#[A-Fa-f0-9]{6}", paint) or node.get("stroke", "none") != "none":
                raise ValueError("Non-solid paint")
            yield parent, node, matrix, _geometry(node, matrix, winding), winding, paint


def _footprint(node, matrix, rule, box, scale):
    x0, y0, x1, y1 = box
    w, h = x1-x0, y1-y0
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(w), height=str(h),
                      viewBox=f"{x0/scale} {y0/scale} {w/scale} {h/scale}",
                      preserveAspectRatio="none")
    item = ET.SubElement(root, _tag(node), dict(node.attrib))
    item.set("fill", "black")
    item.set("fill-rule", rule)
    item.set("shape-rendering", "crispEdges")
    if matrix != Identity:
        item.set("transform", "matrix(" + " ".join(map(str, matrix)) + ")")
    raw = resvg_py.svg_to_bytes(svg_string=ET.tostring(root, encoding="unicode"))
    with Image.open(io.BytesIO(raw)) as im:
        return np.asarray(im.convert("RGBA"))[:, :, 3] > 127


def _overpaint(faces, height, width):
    # Only the overlap search is sampled. All cuts below use the original Beziers.
    scale = min(2., (4_000_000 / (width * height)) ** .5)
    w, h = math.ceil(width * scale), math.ceil(height * scale)
    owners = np.zeros((h, w), np.int32)
    covered = defaultdict(list)
    for index, (_, node, matrix, geom, rule, _) in enumerate(faces, 1):
        l, t, r, b = geom.bounds
        x, y = max(0, math.floor(l*scale)), max(0, math.floor(t*scale))
        X, Y = min(w, math.ceil(r*scale)), min(h, math.ceil(b*scale))
        if x >= X or y >= Y:
            continue
        region = owners[y:Y, x:X]
        mask = _footprint(node, matrix, rule, (x, y, X, Y), scale)
        for previous in np.unique(region[mask]):
            if previous:
                covered[int(previous)-1].append(index-1)
        region[mask] = index
    return covered


def _difference(face, cutters):
    if len(cutters) == 1:
        return pathops.op(face, cutters[0], pathops.PathOp.DIFFERENCE)
    builder = pathops.OpBuilder()
    for shape in cutters:
        builder.add(shape, pathops.PathOp.UNION)
    return pathops.op(face, builder.resolve(), pathops.PathOp.DIFFERENCE)


def _segments(shape):
    last = start = None
    for op, pts in shape.segments:
        if op == "moveTo":
            start = pts[0]
        elif op == "closePath":
            if last != start:
                yield "lineTo", (last, start)
        elif op != "endPath":
            yield op, (last, *pts)
        last = pts[-1] if pts else None


def _coordinate(value):
    return format(value, ".5f").rstrip("0").rstrip(".") or "0"


def _cut_edge(original, visible):
    # A new edge has original material on *both* sides. Existing edges, including
    # holes and the outer silhouette, already have their own antialiasing.
    original_edges = {pts for _, pts in _segments(original)}
    pen = SVGPathPen(None, ntos=_coordinate)
    last = None
    for verb, pts in _segments(visible):
        if pts in original_edges or pts[::-1] in original_edges:
            continue
        mid = list(pts)
        while len(mid) > 2:  # de Casteljau at t=.5; the last segment is tangent.
            mid = [((a[0]+b[0])*.5, (a[1]+b[1])*.5) for a, b in zip(mid, mid[1:])]
        (ax, ay), (bx, by) = mid
        length = math.hypot(bx-ax, by-ay)
        if length < .0001:
            continue
        x, y = (ax+bx)*.5, (ay+by)*.5
        nx, ny = (by-ay)*.03/length, (ax-bx)*.03/length
        if not (original.contains((x+nx, y+ny)) and original.contains((x-nx, y-ny))):
            continue
        if last != pts[0]:
            pen.moveTo(pts[0])
        getattr(pen, verb)(*pts[1:])
        last = pts[-1]
    return pen.getCommands()


def finish_opaque_faces(root, size, diagnostics=None):
    """Cut later flat paints out of earlier ones, including post-fit detail patches."""
    height, width = size
    if any(root.get(key) for key in ("mask", "style", "filter", "clip-path", "transform")):
        return root
    if float(root.get("fill-opacity", 1)) != 1:
        return root
    if tuple(map(float, root.get("viewBox", "").split())) != (0, 0, width, height):
        return root
    try:
        faces = list(_faces(root, fill=root.get("fill", "black"), rule=root.get("fill-rule", "nonzero")))
    except ValueError:
        return root
    if len(faces) < 2:
        return root
    try:
        covered = _overpaint(faces, height, width)
    except BaseException as error:
        # No SVG has been mutated yet. The shared-boundary graph already has
        # editable holes even if the native renderer rejects an extreme path.
        if type(error).__name__ != "PanicException":
            raise
        if diagnostics is not None:
            diagnostics["face_ownership"] = dict(coverage_failed=True)
        return root
    changed = removed = unresolved = 0
    ns = root.tag[:-len(_tag(root))]
    seams = ET.Element(ns+"g", fill="none", attrib={"stroke-width":"2", "stroke-linecap":"round",
                                                    "stroke-linejoin":"round"})
    for lower, uppers in covered.items():
        parent, node, matrix, shape, _, ink = faces[lower]
        cutters = [faces[i][3] for i in uppers]
        try:
            visible = _difference(shape, cutters)
        except pathops.PathOpsError:
            # Small shared-edge numerical degeneracies can be ill-conditioned
            # far from the origin. Evaluate in local coordinates before giving up.
            x, y = shape.bounds[:2]
            try:
                local = lambda p: p.transform(1, 0, 0, 1, -x, -y)
                visible = _difference(local(shape), [local(c) for c in cutters])
                visible = visible.transform(1, 0, 0, 1, x, y)
            except pathops.PathOpsError:
                unresolved += 1
                continue
        if not len(visible):
            parent.remove(node)
            removed += 1
        elif shape.area - visible.area > .01:
            edge = _cut_edge(shape, visible)
            if edge:
                ET.SubElement(seams, ns+"path", d=edge, stroke=ink,
                              attrib={"vector-effect":"non-scaling-stroke"})
            # Preserve the original selection handle, group, paint and transform.
            # Winding is explicit because a difference may contain holes or islands.
            if matrix != Identity:
                visible = visible.transform(*matrix.inverse())
            pen = SVGPathPen(None, ntos=_coordinate)
            visible.draw(pen)
            for attr in ("x", "y", "width", "height", "rx", "ry", "r", "cx", "cy", "points"):
                node.attrib.pop(attr, None)
            node.tag = node.tag[:-len(_tag(node))] + "path"
            node.set("d", pen.getCommands())
            node.set("fill-rule", "nonzero")
            changed += 1
    if len(seams):
        # The new seams sit above the older seam underpaint and below all faces.
        first = next((i for i, node in enumerate(root) if _tag(node) not in ("defs", "clipPath")
                      and node.get("fill") != "none"), len(root))
        root.insert(first, seams)
    if removed:
        for parent in root.iter():
            for node in list(parent):
                if _tag(node) == "g" and node.get(EDIT_FACE_COUNT):
                    if len(node):
                        node.set(EDIT_FACE_COUNT, str(len(node)))
                    else:
                        parent.remove(node)
    if diagnostics is not None:
        diagnostics["face_ownership"] = dict(trimmed=changed, hidden_removed=removed, seam_paths=len(seams),
                                             unresolved=unresolved)
    return root
