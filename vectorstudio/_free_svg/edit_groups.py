"""Associate nearby same-paint faces without changing their drawing order."""
import io
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat

import cv2
import numpy as np
import pathops
import resvg_py
from fontTools.svgLib.path import parse_path
from PIL import Image
from scipy import ndimage as ndi


NS = "{http://www.w3.org/2000/svg}"
PAINT = re.compile(r"#[0-9a-fA-F]{6}\Z")
SVG_NUMBER = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?")
START_TAG = re.compile(rb"""(?:[^'"<>]+|"[^"]*"|'[^']*')*>""")
SHAPES = {"path", "circle", "rect", "ellipse", "polygon", "polyline"}


def svg_path_data(path):
    from fontTools.pens.svgPathPen import SVGPathPen

    # Skia stores single-precision coordinates. Shortest round-trip decimals
    # recover source values such as 1232.31 instead of printing 1232.310059.
    pen = SVGPathPen(None, ntos=lambda v: np.format_float_positional(np.float32(v), unique=True, trim="-"))
    path.draw(pen)
    return pen.getCommands()


def local_name(e):
    return e.tag.rsplit("}", 1)[-1]


def parse_outline(data):
    result = pathops.Path()
    parse_path(" ".join(data.split()), result.getPen())
    return result


def child_byte_spans(data):
    """Locate direct children in the original UTF-8 stream, including self-closing tags."""
    parser = expat.ParserCreate()
    spans = []
    level = 0
    self_closed = False

    def start(tag, attrs):
        nonlocal level, self_closed
        if level == 1:
            pos = parser.CurrentByteIndex
            stop = START_TAG.match(data, pos + 1).end()
            self_closed = data[stop - 2 : stop] == b"/>"
            spans.append([pos, None])
        level += 1

    def end(tag):
        nonlocal level
        level -= 1
        if level == 1:
            pos = parser.CurrentByteIndex
            if not self_closed:
                pos = data.index(b">", pos) + 1
            spans[-1][1] = pos

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(data, True)
    return spans


@dataclass
class Face:
    node: ET.Element
    fill: str
    box: tuple
    path: object = None
    area: float = 0.0
    eligible: bool = False


def is_constructed_symbol(d, path):
    """Protect complete filleted symbols and simple, bilaterally symmetric connectors."""
    if len(d) > 2200:
        return False
    cmds = re.findall(r"([MLHVQCASTZmlhvqcastz])([^MLHVQCASTZmlhvqcastz]*)", d)
    kinds = [k.upper() for k, _ in cmds]
    if kinds.count("M") != 1 or kinds.count("Z") != 1:
        return False
    arcs = [values for kind, values in cmds if kind.upper() == "A"]
    if arcs:
        tail = kinds[1:-1]
        if (
            not 3 <= len(arcs) <= 18
            or set(tail) - {"A", "L"}
            or any(first == second for first, second in zip(tail, tail[1:]))
        ):
            return False
        numbers = [SVG_NUMBER.findall(values)[:2] for values in arcs]
        if any(len(pair) != 2 for pair in numbers):
            return False
        radii = np.asarray(numbers, dtype=float)
        if radii.shape != (len(arcs), 2) or not np.all(radii > 0):
            return False
        return np.ptp(radii) <= max(0.012, 0.05 * float(radii.max()))
    if set(kinds) - {"M", "L", "H", "V", "Z"} or path.isConvex:
        return False
    pts = np.asarray(path.points)
    if not 6 <= len(pts) <= 13:
        return False
    if np.array_equal(pts[0], pts[-1]):
        pts = pts[:-1]
    pts = pts - pts.mean(axis=0)
    tolerance = max(0.05, 0.032 * float(np.max(np.ptp(pts, axis=0))))
    for axis in np.linalg.eigh(pts.T @ pts)[1].T:
        mirror = 2 * (pts @ axis)[:, None] * axis - pts
        distances = np.sum((pts[:, None, :] - mirror[None, :, :]) ** 2, axis=2)
        if np.max(np.min(distances, axis=1)) <= tolerance * tolerance:
            return True
    return False


def measure_face(node, canvas):
    """Only unbound plain paths may lose their independent selection handle."""
    tag = local_name(node)
    ink = node.get("fill", "").lower()
    full = Face(node, ink, canvas)
    if tag in ("defs", "clipPath", "metadata", "title", "desc"):
        return Face(node, "", (0, 0, 0, 0))
    if tag not in SHAPES or len(node):
        return full
    f = lambda k: float(node.get(k, 0))
    try:
        if tag == "path":
            d = node.get("d", "").strip()
            p = parse_outline(d)
            if not len(p):
                return full
            full.box = tuple(p.bounds)
            if node.get("transform") is None and set(node.attrib) <= {
                "d",
                "fill",
                "fill-rule",
            }:
                if (
                    PAINT.fullmatch(ink)
                    and d.startswith("M")
                    and d[-1:] in ("Z", "z")
                    and node.get("fill-rule", "nonzero") == "nonzero"
                ):
                    full.path = p
                    full.area = abs(p.area)
                    full.eligible = full.area > 0 and not is_constructed_symbol(d, p)
            box = full.box
        elif tag == "rect":
            x, y = f("x"), f("y")
            box = (x, y, x + f("width"), y + f("height"))
        elif tag in ("circle", "ellipse"):
            a, b = (f("r"), f("r")) if tag == "circle" else (f("rx"), f("ry"))
            box = (f("cx") - a, f("cy") - b, f("cx") + a, f("cy") + b)
        else:
            return full
        transform = node.get("transform")
        if transform:
            # Rotated native shapes retain their own handles. A containing
            # circle is sufficient as a conservative z-order barrier.
            m = re.fullmatch(
                r"translate\(([-+\d.eE]+)[, ]+([-+\d.eE]+)\)(?:\s*rotate\(([-+\d.eE]+)\))?",
                transform,
            )
            if m:
                x, y = float(m[1]), float(m[2])
                rad = math.hypot(
                    max(abs(box[0]), abs(box[2])), max(abs(box[1]), abs(box[3]))
                )
                box = (x - rad, y - rad, x + rad, y + rad)
            else:
                box = canvas
        # Decorations and inherited effects can extend the painted bounds.
        if {
            "filter",
            "style",
            "mask",
            "stroke",
            "marker-start",
            "marker-end",
            "class",
            "id",
            "opacity",
        } & node.attrib.keys():
            box = canvas
        full.box = box
    except (ValueError, TypeError, OverflowError, pathops.PathOpsError):
        return Face(node, ink, canvas)
    return full


def render_face_ids(root, faces, size):
    doc = ET.Element(
        "svg",
        xmlns=NS[1:-1],
        width=str(size[0]),
        height=str(size[1]),
        viewBox=root.attrib["viewBox"],
        attrib={"shape-rendering": "crispEdges"},
    )
    for i, face in enumerate(faces[1:], 1):
        node = face.node
        if local_name(node) not in SHAPES or face.fill in ("none", "transparent"):
            continue
        attrs = node.attrib.copy()
        attrs.update(fill=f"#{(i*0x6c9ac5) & 0xffffff:06x}", stroke="none")
        attrs.pop("fill-opacity", None)
        ET.SubElement(doc, local_name(node), attrs)
    data = resvg_py.svg_to_bytes(svg_string=ET.tostring(doc, encoding="unicode"))
    with Image.open(io.BytesIO(data)) as im:
        rgb = np.asarray(im.convert("RGB")).astype("uint32")
    code = (rgb[:, :, 0] << 16) | (rgb[:, :, 1] << 8) | rgb[:, :, 2]
    ids = (code * pow(0x6C9AC5, -1, 2**24)) & 0xFFFFFF
    ids[ids >= len(faces)] = 0
    return ids.astype("int32")


def _contacts(ids, n):
    edges = []
    for z in (ids, ids.T):
        a, b = z[:, :-1], z[:, 1:]
        mask = a != b
        a, b = a[mask], b[mask]
        edges.append(np.minimum(a, b).astype("i8") * n + np.maximum(a, b))
    k, c = np.unique(np.concatenate(edges), return_counts=True)
    neighbors = [dict() for _ in range(n)]
    for u, v, amount in zip(k // n, k % n, c):
        neighbors[u][int(v)] = int(amount)
        neighbors[v][int(u)] = int(amount)
    return neighbors


def _outline_count(path):
    return sum(not ring.clockwise for ring in path.contours)


def _connected(a, b):
    """A raster contact is only a proposal. Demand one actual vector exterior."""
    try:
        merged = pathops.op(a, b, pathops.PathOp.UNION, clockwise=False)
        return _outline_count(merged) == 1
    except pathops.PathOpsError:
        return False


def find_pairs(faces, ids, gap, unit, px_scale, mode):
    n = len(faces)
    counts = np.bincount(ids.ravel(), minlength=n)
    bounds = np.asarray([f.box for f in faces])
    ext = np.maximum(0.0, bounds[:, 2:] - bounds[:, :2]) * px_scale
    side = ext.max(axis=1)
    area = np.array([f.area for f in faces]) * px_scale**2
    eligible = (
        np.array([f.eligible for f in faces]) & (counts >= 2) & (side <= 108 * unit)
    )
    small = eligible & (area <= 160 * unit**2) & (side <= 36 * unit)
    colors = np.array(
        [int(f.fill[1:], 16) if PAINT.fullmatch(f.fill) else -1 for f in faces]
    )
    neighbors = _contacts(ids, n)
    perimeter = np.array([sum(row.values()) for row in neighbors])
    # Different fitted faces of one material frequently carry slightly different
    # background shades. Use those shades only to identify the neighbourhood;
    # the fragments being combined must still have exactly the same SVG paint.
    rgb = np.array(
        [
            [(max(0, k) >> 16) & 255, (max(0, k) >> 8) & 255, max(0, k) & 255]
            for k in colors
        ],
        dtype="f",
    )
    lab = cv2.cvtColor((rgb / 255).reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3)
    host_lists = []
    for i, row in enumerate(neighbors):
        host_lists.append(
            [
                j
                for j, c in sorted(row.items(), key=lambda item: -item[1])[:3]
                if c >= max(2, 0.15 * perimeter[i])
                and colors[j] != colors[i]
                and (j == 0 or colors[j] >= 0)
            ]
        )
    slices = ndi.find_objects(ids, max_label=n - 1)
    pairs = {}
    for i in np.flatnonzero(small):
        box = slices[i - 1]
        if not box:
            continue
        for j, length in neighbors[i].items():
            if not eligible[j] or colors[j] != colors[i] or length < 1:
                continue
            key = (min(i, j), max(i, j))
            if key not in pairs and _connected(faces[i].path, faces[j].path):
                pairs[key] = (0, 0.0)
        if mode == "touching":
            continue
        off = int(math.ceil(gap + 2))
        block = ids[
            max(0, box[0].start - off) : box[0].stop + off,
            max(0, box[1].start - off) : box[1].stop + off,
        ]
        mine = block == i
        distance = cv2.distanceTransform((~mine).astype("uint8"), cv2.DIST_L2, 5)
        near = distance <= gap + 1
        candidate = np.unique(
            block[near & ~mine & eligible[block] & (colors[block] == colors[i])]
        )
        if not len(candidate):
            continue
        reach = {}
        border = cv2.dilate(mine.astype("uint8"), None) != 0
        for j in candidate:
            key = (min(i, j), max(i, j))
            if key in pairs:
                continue
            # Similar-sized compact convex marks often identify independent dots
            # or symbols. Keep those individually selectable across a gap.
            comparable = min(area[i], area[j]) >= 0.62 * max(area[i], area[j])
            if comparable and faces[i].path.isConvex and faces[j].path.isConvex:
                continue
            contexts = [
                (u, v)
                for u in host_lists[i]
                for v in host_lists[j]
                if min(counts[u], counts[v]) >= 2 * min(counts[i], counts[j])
                and (u == v or (u and v and np.linalg.norm(lab[u] - lab[v]) <= 13.0))
            ]
            target = block == j
            for u, v in contexts:
                # Both fragments must touch the same connected part of one
                # surrounding face inside this local window. A divider blocks it.
                marker = (min(u, v), max(u, v))
                if marker not in reach:
                    if u == v:
                        bridge = near & (block == u)
                    else:
                        candidates = np.unique(block[near])
                        close = candidates[
                            (colors[candidates] >= 0)
                            & (colors[candidates] != colors[i])
                            & (
                                np.linalg.norm(
                                    lab[candidates] - (lab[u] + lab[v]) * 0.5, axis=1
                                )
                                <= 13.0
                            )
                        ]
                        bridge = near & np.isin(block, close)
                    _, parts = cv2.connectedComponents(
                        bridge.astype("uint8"), connectivity=4
                    )
                    starts = np.unique(parts[border & bridge])
                    walk = (
                        np.isin(parts, starts) if len(starts) else np.zeros_like(mine)
                    )
                    reach[marker] = cv2.dilate(walk.astype("uint8"), None).astype(bool)
                visible = near & target & reach[marker]
                if visible.any():
                    d = float(distance[visible].min())
                    pairs[key] = (1, d)
                    break
    return sorted(
        ((typ, d, int(a), int(b)) for (a, b), (typ, d) in pairs.items()),
        key=lambda edge: (
            edge[0],
            edge[1],
            min(area[edge[2]], area[edge[3]]),
            edge[2],
            edge[3],
        ),
    )


@dataclass
class Bundle:
    members: tuple
    box: tuple
    union: bool


def plan_groups(faces, pairs, scale, unit, gap):
    """Contract nodes of the SVG paint-order DAG, never reversing a possible overlap."""
    import heapq

    n = len(faces)
    bounds = np.asarray([f.box for f in faces])
    for i in range(1, n):
        if local_name(faces[i].node) not in SHAPES:
            bounds[i] = faces[0].box
    predecessors = [set() for _ in faces]
    successors = [set() for _ in faces]
    # At the smallest verified zoom a pixel is two analysis units wide.
    # Even analytically disjoint edges can contribute to the same antialias sample.
    padding = 3.0 / scale
    for i in range(1, n):
        x, y, X, Y = bounds[i]
        box = bounds[1:i]
        hit = 1 + np.flatnonzero(
            (box[:, 2] >= x - padding)
            & (box[:, 0] <= X + padding)
            & (box[:, 3] >= y - padding)
            & (box[:, 1] <= Y + padding)
        )
        predecessors[i].update(map(int, hit))
        for j in hit:
            successors[j].add(i)

    def through(a, b):
        # A direct edge can be internal to a merged object. A path through a
        # third object would turn into a cycle and require a change in stacking.
        front = successors[a] - {b}
        back = predecessors[b] - {a}
        if front & back:
            return True
        seen_f, seen_b = set(front), set(back)
        while front and back:
            if len(front) <= len(back):
                nxt = set().union(*(successors[k] for k in front)) - seen_f
                if nxt & seen_b or b in nxt:
                    return True
                seen_f.update(nxt)
                front = nxt
            else:
                nxt = set().union(*(predecessors[k] for k in back)) - seen_b
                if nxt & seen_f or a in nxt:
                    return True
                seen_b.update(nxt)
                back = nxt
        return False

    owner = list(range(n))
    clusters = {}
    for kind, _, i, j in pairs:
        a, b = owner[i], owner[j]
        if a == b:
            continue
        left = clusters.get(a) or Bundle((a,), faces[a].box, False)
        right = clusters.get(b) or Bundle((b,), faces[b].box, False)
        members = tuple(sorted(left.members + right.members))
        if len(members) > 8:
            continue
        x, y, X, Y = box = (
            min(left.box[0], right.box[0]),
            min(left.box[1], right.box[1]),
            max(left.box[2], right.box[2]),
            max(left.box[3], right.box[3]),
        )
        biggest = max(
            max(faces[k].box[2] - faces[k].box[0], faces[k].box[3] - faces[k].box[1])
            * scale
            for k in members
        )
        if max(X - x, Y - y) * scale > min(
            110 * unit, max(43 * unit, biggest + 1.5 * gap)
        ):
            continue
        if through(a, b) or through(b, a):
            continue
        # Keep the earliest member as the stable priority for topological sort.
        if a > b:
            a, b = b, a
        pred = (predecessors[a] | predecessors[b]) - {a, b}
        succ = (successors[a] | successors[b]) - {a, b}
        for t in predecessors[b]:
            successors[t].discard(b)
        for t in successors[b]:
            predecessors[t].discard(b)
        for t in pred:
            successors[t].add(a)
        for t in succ:
            predecessors[t].add(a)
        predecessors[a], successors[a] = pred, succ
        predecessors[b], successors[b] = set(), set()
        clusters.pop(b, None)
        clusters[a] = Bundle(members, box, left.union or right.union or kind == 0)
        for k in members:
            owner[k] = a
    live = [i for i in range(1, n) if owner[i] == i]
    degree = {i: len(predecessors[i]) for i in live}
    ready = [i for i in live if degree[i] == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        i = heapq.heappop(ready)
        group = clusters.get(i)
        order.append(group.members if group else (i,))
        for nxt in successors[i]:
            degree[nxt] -= 1
            if degree[nxt] == 0:
                heapq.heappush(ready, nxt)
    if len(order) != len(live):
        raise RuntimeError("Cyclic paint ordering")
    return list(clusters.values()), order


def merge_outlines(bundle, faces, raw_paths):
    # Raw subpaths are safe only when no two interiors with opposite winding
    # overlap. A boolean union also removes internal edges of genuine neighbours.
    solid = bundle.union
    for n, i in enumerate(bundle.members):
        if solid:
            break
        for j in bundle.members[:n]:
            a, b = faces[i], faces[j]
            if (
                min(a.box[2], b.box[2]) > max(a.box[0], b.box[0])
                and min(a.box[3], b.box[3]) > max(a.box[1], b.box[1])
                and len(pathops.op(a.path, b.path, pathops.PathOp.INTERSECTION))
            ):
                solid = True
                break
    if not solid:
        return b" ".join(raw_paths[i] for i in bundle.members)
    builder = pathops.OpBuilder(clockwise=False)
    for i in bundle.members:
        builder.add(faces[i].path, pathops.PathOp.UNION)
    result = builder.resolve()
    if not len(result):
        return b""
    bundle.union = _outline_count(result) == 1
    path_text = svg_path_data(result)
    if len(pathops.op(result, parse_outline(path_text), pathops.PathOp.XOR)):
        return b""
    return path_text.encode("ascii")


def can_group(root):
    """Return whether grouping is safe for this static SVG paint tree."""
    if set(root.attrib) - {"viewBox", "version", "width", "height"} or not root.get(
        "viewBox"
    ):
        return False
    for node in root:
        tag = local_name(node)
        if tag not in SHAPES | {"defs", "clipPath", "g", "title", "desc", "metadata"}:
            return False
        if tag == "g" and (
            node.get("fill") != "none" or any(local_name(c) not in SHAPES for c in node)
        ):
            return False
    for e in root.iter():
        if local_name(e) in (
            "style",
            "script",
            "use",
            "animate",
            "animateTransform",
            "set",
            "foreignObject",
            "image",
            "text",
        ):
            return False
        if e.attrib.keys() & {
            "class",
            "style",
            "filter",
            "mask",
            "display",
            "visibility",
            "mix-blend-mode",
            "isolation",
        }:
            return False
        if any(k.startswith("on") or k.rsplit("}", 1)[-1] == "href" for k in e.attrib):
            return False
    return True


def write_bytes(output, data):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, suffix=".tmp", delete=False
    ) as f:
        stage = Path(f.name)
    try:
        stage.write_bytes(data)
        os.replace(stage, output)
    finally:
        stage.unlink(missing_ok=True)
