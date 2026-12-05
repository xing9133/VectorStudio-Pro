"""Compose a structured-only SVG from one source and its explicitly reviewed labels."""

from pathlib import Path
import shutil
import tempfile
from xml.etree import ElementTree as ET

from .labels import _digest, _output_path, _write_new, export_label_layer
from .shapes import export_candidate_shapes

SVG_NS = "http://www.w3.org/2000/svg"


def _assemble_layers(shapes, labels, digest):
    ns = f"{{{SVG_NS}}}"
    keys = ("width", "height", "viewBox")
    dimensions = {key: shapes.get(key) for key in keys}
    if (shapes.tag != ns + "svg" or labels.tag != ns + "svg" or not all(dimensions.values()) or
            any(value != labels.get(key) for key, value in dimensions.items())):
        raise RuntimeError("Shape and label canvases do not match.")
    shape_group = shapes.find(f"{ns}g[@id='vs-shape-candidates']")
    label_group = labels.find(f"{ns}g[@id='vs-reviewed-labels']")
    if shape_group is None or label_group is None:
        raise RuntimeError("A structured SVG layer is missing.")
    nodes = list(shape_group)
    text = list(label_group)
    ids = {node.get("id") for node in nodes}
    text_ids = {node.get("id") for node in text}
    if (not nodes or not text or None in ids or None in text_ids or
            len(ids) != len(nodes) or len(text_ids) != len(text) or ids & text_ids or
            any(node.tag not in {ns + tag for tag in ("rect", "circle", "ellipse", "line", "polygon", "path")}
                for node in nodes) or any(node.tag != ns + "text" for node in text)):
        raise RuntimeError("Unexpected objects in generated source layers.")
    node_ids = {node.get("id") for node in nodes if
                node.tag in {ns + tag for tag in ("rect", "circle", "ellipse")} or
                node.get("data-vs-shape") == "diamond"}
    for node in nodes:
        origin, target = node.get("data-vs-from"), node.get("data-vs-to")
        if origin is not None or target is not None:
            if origin not in node_ids or target not in node_ids or origin == target:
                raise RuntimeError("A generated connector has invalid endpoints.")
    combined = ET.Element(ns + "svg", {**dimensions, "data-vs-mode": "structured-only",
                                        "data-vs-source-sha256": digest})
    ET.SubElement(combined, ns + "desc").text = (
        "Detected graphic candidates and reviewed text only. "
        "Unsupported detail is omitted. No traced glyphs or background image are embedded."
    )
    combined.extend((shape_group, label_group))
    return ET.tostring(combined, xml_declaration=True, encoding="UTF-8")


def compose_diagram(source: Path, manifest: Path, output: Path):
    """Export native candidates and reviewed text, never a traced glyph or raster underlay."""
    source = Path(source).resolve(strict=True)
    manifest = Path(manifest).resolve(strict=True)
    target = _output_path(output, ".svg", source, manifest)
    before = _digest(source)
    with tempfile.TemporaryDirectory(prefix="vectorstudio-compose-") as temp:
        folder = Path(temp)
        snapshot = folder / ("source" + source.suffix)
        shutil.copyfile(source, snapshot)
        if _digest(snapshot) != before:
            raise RuntimeError("Source changed while preparing the diagram.")
        text_svg, shape_svg = folder / "labels.svg", folder / "shapes.svg"
        text_result = export_label_layer(snapshot, manifest, text_svg)
        shape_result = export_candidate_shapes(snapshot, shape_svg)
        if not shape_result["candidates"]:
            raise ValueError("No recognizable graphic candidates; export the reviewed text separately.")
        combined = _assemble_layers(ET.parse(shape_svg).getroot(), ET.parse(text_svg).getroot(), before)
        if _digest(source) != before:
            raise RuntimeError("Source changed during composition; rerun with a stable file.")
        _write_new(target, combined, validate=True)
    return {"output": str(target), "mode": "structured-only", "shapes": shape_result["candidates"],
            "linked_candidates": shape_result["linked_candidates"], "labels": text_result["labels"],
            "complete_trace": False, "shape_review_required": True}
