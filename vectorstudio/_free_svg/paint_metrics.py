"""Raster measurements used to compare editable paints with the source pixels."""
import io
import xml.etree.ElementTree as ET

import cv2
import numpy as np
from PIL import Image
import resvg_py


def to_hex(c):
    v = np.clip(np.round(np.asarray(c, np.float64)), 0, 255).astype(int)
    return "#%02x%02x%02x" % tuple(v)


def face_ownership(root, alpha, w, h, scale):
    visible = np.flatnonzero(alpha[1:] > 0) + 1
    doc = ET.Element(
        "svg", xmlns="http://www.w3.org/2000/svg", viewBox=root.get("viewBox")
    )
    doc.set("shape-rendering", "crispEdges")
    shapes = [e for e in root if e.get("fill", "").startswith("#")]
    if len(shapes) != len(visible):
        return None
    for face, e in zip(visible, shapes):
        attrs = dict(e.attrib)
        attrs["fill"] = f"#{face:06x}"
        attrs.pop("fill-opacity", None)
        ET.SubElement(doc, e.tag, attrs)
    raw = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(doc, encoding="unicode"),
        width=w * scale,
        height=h * scale,
    )
    pixels = np.array(Image.open(io.BytesIO(raw)).convert("RGB")).astype("int32")
    own = (pixels[:, :, 0] << 16) | (pixels[:, :, 1] << 8) | pixels[:, :, 2]
    own[own >= len(alpha)] = 0
    return own


def paint_errors(source, rendered):
    """Pixelwise RGB absolute error and local 7x7 luminance SSIM."""
    src = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY).astype("f")
    dst = cv2.cvtColor(rendered, cv2.COLOR_RGB2GRAY).astype("f")
    mean = lambda a: cv2.blur(a, (7, 7))
    x, y = mean(src), mean(dst)
    var = np.maximum(0.0, mean(src * src) - x * x) + np.maximum(
        0.0, mean(dst * dst) - y * y
    )
    luminance = (2 * x * y + 6.5025) / (x * x + y * y + 6.5025)
    similarity = luminance * (2 * (mean(src * dst) - x * y) + 58.5225) / (var + 58.5225)
    return abs(source.astype("f") - rendered).mean(axis=2), similarity


def paint_score(source, rendered):
    return tuple(float(values.mean()) for values in paint_errors(source, rendered))
