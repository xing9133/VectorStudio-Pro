"""Conservative offline primitives for flat diagram art, not scientific imagery."""

from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image

from .attached_arrows import recover_attached
from .connector_candidates import suggest_links
from .engine import read_diagram
from .flow_primitives import match_flow
from .workflow_nodes import color_nodes
from .labels import _digest, _output_path, _write_new


MAX_PIXELS = 4_000_000
MAX_CANDIDATES = 1000


def _disk(w, h):
    xs = ((np.arange(w) + 0.5 - w / 2) / (w / 2)) ** 2
    ys = ((np.arange(h) + 0.5 - h / 2) / (h / 2)) ** 2
    return (ys[:, None] + xs[None, :]) <= 1


def _iou(left, right):
    return np.count_nonzero(left & right) / np.count_nonzero(left | right)


def _outline(active, contours, children, w, h):
    """Match a single centered hole with consistent stroke thickness."""
    if len(children) != 1:
        return None
    hx, hy, hw, hh = cv2.boundingRect(contours[int(children[0])])
    # The contour traces the neighboring foreground pixels, not the hole interior.
    sides = (hx + 1, hy + 1, w - hx - hw + 1, h - hy - hh + 1)
    stroke = float(np.median(sides))
    if stroke < 3 or stroke > 0.2 * min(w, h) or max(sides) - min(sides) > max(2, 0.3 * stroke):
        return None
    t = round(stroke)
    box = np.ones((h, w), dtype=bool)
    box[t:h-t, t:w-t] = False
    ellipse = _disk(w, h)
    ellipse[t:h-t, t:w-t] &= ~_disk(w - 2*t, h - 2*t)
    rect_score, ellipse_score = _iou(active, box), _iou(active, ellipse)
    if rect_score >= 0.86 and rect_score > ellipse_score:
        return "rect", t
    if ellipse_score >= 0.84:
        return ("circle" if w == h else "ellipse"), t
    return None


def _detect(source: Path):
    original = read_diagram(source)
    if original.width * original.height > MAX_PIXELS:
        raise ValueError("Shape scan supports up to 4 megapixels; crop the diagram first.")
    white = Image.new("RGBA", original.size, "white")
    white.alpha_composite(original)
    rgb = np.asarray(white.convert("RGB"), dtype=np.int16)
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    background = np.median(border, axis=0)
    if np.mean(np.max(np.abs(border - background), axis=1) <= 24) < 0.92:
        return original.size, [], [], "nonuniform_border"
    contrast = np.max(np.abs(rgb - background), axis=2)
    count, groups, stats, _ = cv2.connectedComponentsWithStats(
        (contrast >= 42).astype(np.uint8), connectivity=8)
    found = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < 132 or min(w, h) < 3:
            continue
        if x == 0 or y == 0 or x + w == original.width or y + h == original.height:
            continue
        density = area / (w * h)
        if density < 0.05:
            continue
        active = groups[y:y+h, x:x+w] == i
        flow = match_flow(active)
        points = None
        stroke = 0
        if flow is not None:
            kind, points, stroke = flow
        else:
            if min(w, h) < 20 or area < 300 or min(w, h) / max(w, h) < 0.25:
                continue
            contours, hierarchy = cv2.findContours(active.astype(np.uint8), cv2.RETR_CCOMP,
                                                   cv2.CHAIN_APPROX_SIMPLE)
            children = np.flatnonzero(hierarchy[0, :, 3] >= 0) if hierarchy is not None else []
            if len(children):
                outline = _outline(active, contours, children, w, h)
                if outline is None:
                    continue
                kind, stroke = outline
            elif density >= 0.97:
                kind = "rect"
            elif density >= 0.72 and _iou(active, _disk(w, h)) >= 0.965:
                kind = "circle" if w == h else "ellipse"
            else:
                continue
        # Interior color excludes most of the anti-aliased/JPEG edge.
        kernel = 3 if stroke or kind == "arrow" else 5
        interior = cv2.erode(active.astype(np.uint8), np.ones((kernel, kernel), dtype=np.uint8),
                             borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
        colors = rgb[y:y+h, x:x+w][interior]
        if not len(colors):
            continue
        median = np.median(colors, axis=0).astype(int)
        if np.mean(np.max(np.abs(colors - median), axis=1) <= 24) < 0.95:
            continue
        found.append((y, x, w, h, kind, "#" + "".join(f"{v:02x}" for v in median), stroke, points))
        if len(found) > MAX_CANDIDATES:
            raise ValueError("Too many shape candidates; crop the diagram first.")
    occupied = [shape[:4] for shape in found]
    for candidate in color_nodes(rgb, background, occupied):
        found.append(candidate)
        if len(found) > MAX_CANDIDATES:
            raise ValueError("Too many shape candidates; crop the diagram first.")
    found.sort(key=lambda shape: shape[:2])
    attached = recover_attached(rgb, found)
    if len(found) + len(attached) > MAX_CANDIDATES:
        raise ValueError("Too many shape candidates; crop the diagram first.")
    return original.size, found, attached, None


def export_candidate_shapes(source: Path, output: Path):
    """Export only suggested primitives into a new transparent, editable SVG."""
    source = Path(source).resolve(strict=True)
    output = _output_path(output, ".svg", source)
    before = _digest(source)
    (width, height), shapes, attached, reason = _detect(source)
    if _digest(source) != before:
        raise RuntimeError("Source changed during shape detection; rerun with a stable file.")
    if not shapes:
        return {"output": None, "candidates": 0, "counts": {},
                "reason": reason or "no_matching_shapes", "linked_candidates": 0,
                "review_required": True}
    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg",
                            "width": str(width), "height": str(height),
                            "viewBox": f"0 0 {width} {height}"})
    group = ET.SubElement(svg, "g", {"id": "vs-shape-candidates"})
    links = suggest_links(shapes)
    for i, (y, x, w, h, kind, color, stroke, points) in enumerate(shapes, 1):
        tag = kind
        if kind == "line":
            (ax, ay), (bx, by) = points
            attrs = {"x1": f"{x + ax:g}", "y1": f"{y + ay:g}",
                     "x2": f"{x + bx:g}", "y2": f"{y + by:g}"}
        elif kind == "arrow":
            tag = "polygon"
            attrs = {"points": " ".join(f"{x + px:g},{y + py:g}" for px, py in points)}
        elif kind == "diamond":
            tag = "polygon"
            d = stroke / 2
            coords = ((x+w/2, y+d), (x+w-d, y+h/2), (x+w/2, y+h-d), (x+d, y+h/2))
            attrs = {"points": " ".join(f"{px:g},{py:g}" for px, py in coords),
                     "data-vs-shape": "diamond", "stroke-linejoin": "round"}
        elif kind in {"rect", "rounded_rect"}:
            tag = "rect"
            attrs = {"x": f"{x + stroke / 2:g}", "y": f"{y + stroke / 2:g}",
                     "width": str(w - stroke), "height": str(h - stroke)}
            if kind == "rounded_rect":
                attrs["rx"] = f"{points['radius']:g}"
        else:
            attrs = {"cx": f"{x + w / 2:g}", "cy": f"{y + h / 2:g}"}
            if kind == "circle":
                attrs["r"] = f"{(w - stroke) / 2:g}"
            else:
                attrs.update(rx=f"{(w - stroke) / 2:g}", ry=f"{(h - stroke) / 2:g}")
        paint = {"fill": "none", "stroke": color, "stroke-width": str(stroke)} if stroke else {"fill": color}
        if isinstance(points, dict):
            paint = {"fill": color, "stroke": points["stroke"], "stroke-width": str(stroke)}
        if i in links:
            origin, destination = links[i]
            attrs.update({"data-vs-from": f"vs-candidate-{origin}",
                          "data-vs-to": f"vs-candidate-{destination}"})
        ET.SubElement(group, tag, {"id": f"vs-candidate-{i}", **paint, **attrs})
    for i, arrow in enumerate(attached, len(shapes)+1):
        ET.SubElement(group, "path", {
            "id": f"vs-candidate-{i}", "d": arrow.path,
            "data-vs-shape": "outlined-arrow",
            "data-vs-bounds": " ".join(f"{v:g}" for v in arrow.bounds),
            "data-vs-from": f"vs-candidate-{arrow.origin}", "data-vs-to": f"vs-candidate-{arrow.target}",
            "stroke": arrow.color, "stroke-width": str(arrow.stroke),
            "stroke-linejoin": "round", "stroke-linecap": "round", "fill": "none",
        })
    _write_new(output, ET.tostring(svg, encoding="UTF-8", xml_declaration=True), validate=True)
    counts = Counter(shape[4] for shape in shapes)
    if attached:
        counts["arrow"] += len(attached)
    return {"output": str(output), "candidates": len(shapes) + len(attached),
            "counts": dict(counts),
            "linked_candidates": len(links) + len(attached), "review_required": True}
