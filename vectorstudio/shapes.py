"""Conservative offline primitives for flat diagram art, not scientific imagery."""

from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image

from .engine import read_diagram
from .labels import _digest, _output_path, _write_new


MAX_PIXELS = 4_000_000
MAX_CANDIDATES = 1000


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
        return original.size, [], "nonuniform_border"
    contrast = np.max(np.abs(rgb - background), axis=2)
    count, groups, stats, _ = cv2.connectedComponentsWithStats(
        (contrast >= 42).astype(np.uint8), connectivity=8)
    found = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if min(w, h) < 20 or area < 300 or min(w, h) / max(w, h) < 0.25:
            continue
        if x == 0 or y == 0 or x + w == original.width or y + h == original.height:
            continue
        density = area / (w * h)
        if density < 0.72:
            continue
        active = groups[y:y+h, x:x+w] == i
        _, hierarchy = cv2.findContours(active.astype(np.uint8), cv2.RETR_CCOMP,
                                        cv2.CHAIN_APPROX_SIMPLE)
        if hierarchy is not None and np.any(hierarchy[0, :, 3] >= 0):
            continue
        if density >= 0.97:
            kind = "rect"
        else:
            xs = ((np.arange(w) + 0.5 - w/2) / (w/2)) ** 2
            ys = ((np.arange(h) + 0.5 - h/2) / (h/2)) ** 2
            model = (ys[:, None] + xs[None, :]) <= 1
            intersection = np.count_nonzero(active & model)
            score = intersection / (np.count_nonzero(model) + area - intersection)
            if score < 0.965:
                continue
            kind = "circle" if w == h else "ellipse"
        # Use interior pixels so anti-aliasing and JPEG edge ringing do not dominate color.
        interior = cv2.erode(active.astype(np.uint8), np.ones((5, 5), dtype=np.uint8),
                             borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
        colors = rgb[y:y+h, x:x+w][interior]
        if not len(colors):
            continue
        median = np.median(colors, axis=0).astype(int)
        if np.mean(np.max(np.abs(colors - median), axis=1) <= 24) < 0.95:
            continue
        found.append((y, x, w, h, kind, "#" + "".join(f"{v:02x}" for v in median)))
        if len(found) > MAX_CANDIDATES:
            raise ValueError("Too many shape candidates; crop the diagram first.")
    return original.size, sorted(found), None


def export_candidate_shapes(source: Path, output: Path):
    """Export only suggested primitives into a new transparent, editable SVG."""
    source = Path(source).resolve(strict=True)
    output = _output_path(output, ".svg", source)
    before = _digest(source)
    (width, height), shapes, reason = _detect(source)
    if _digest(source) != before:
        raise RuntimeError("Source changed during shape detection; rerun with a stable file.")
    if not shapes:
        return {"output": None, "candidates": 0, "counts": {},
                "reason": reason or "no_matching_solid_shapes", "review_required": True}
    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg",
                            "width": str(width), "height": str(height),
                            "viewBox": f"0 0 {width} {height}"})
    group = ET.SubElement(svg, "g", {"id": "vs-shape-candidates"})
    for i, (y, x, w, h, kind, fill) in enumerate(shapes, 1):
        if kind == "rect":
            attrs = {"x": str(x), "y": str(y), "width": str(w), "height": str(h)}
        else:
            attrs = {"cx": str(x + w / 2), "cy": str(y + h / 2)}
            if kind == "circle":
                attrs["r"] = str(w / 2)
            else:
                attrs.update(rx=str(w / 2), ry=str(h / 2))
        ET.SubElement(group, kind, {"id": f"vs-candidate-{i}", "fill": fill, **attrs})
    _write_new(output, ET.tostring(svg, encoding="UTF-8", xml_declaration=True), validate=True)
    return {"output": str(output), "candidates": len(shapes),
            "counts": dict(Counter(shape[4] for shape in shapes)), "review_required": True}
