"""Score Stage 3 on two published, manually labelled diagrams; no network I/O."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
from xml.etree import ElementTree as ET

from PIL import Image
import resvg_py
import numpy as np

from benchmarks.run import rgb_on_white
from vectorstudio.engine import trace_diagram

from vectorstudio.labels import scan_labels
from vectorstudio.shapes import export_candidate_shapes


ANNOTATIONS = Path(__file__).with_suffix(".json")
FONT_SHA256 = "a4c5bc453ca281d90ea079e596da7ae0dfeb5777497c29ec254e76d97ff6f890"
SVG = "{http://www.w3.org/2000/svg}"


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def iou(a, b):
    iw = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = iw * ih
    return intersection / ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - intersection)


def geometry(node):
    tag = node.tag.removeprefix(SVG)
    def get(name):
        return float(node.get(name))
    pad = float(node.get("stroke-width", 0)) / 2
    if tag == "rect":
        if float(node.get("rx", 0)) > 0:
            tag = "rounded_rect"
        x, y = get("x"), get("y")
        box = x-pad, y-pad, x+get("width")+pad, y+get("height")+pad
    elif tag in {"ellipse", "circle"}:
        rx, ry = (get("r"), get("r")) if tag == "circle" else (get("rx"), get("ry"))
        x, y = get("cx"), get("cy")
        box = x-rx-pad, y-ry-pad, x+rx+pad, y+ry+pad
    elif tag == "line":
        x, y = (get("x1"), get("x2")), (get("y1"), get("y2"))
        box = min(x)-pad*(x[0]==x[1]), min(y)-pad*(y[0]==y[1]), max(x)+pad*(x[0]==x[1]), max(y)+pad*(y[0]==y[1])
    elif tag == "polygon":
        tag = node.get("data-vs-shape", "arrow")
        x, y = zip(*(tuple(map(float, pt.split(","))) for pt in node.get("points").split()))
        box = min(x)-pad, min(y)-pad, max(x)+pad, max(y)+pad
    elif tag == "path" and node.get("data-vs-shape") == "outlined-arrow":
        tag = "arrow"
        box = tuple(map(float, node.get("data-vs-bounds").split()))
    else:
        raise ValueError(f"Unexpected candidate {tag}")
    return tag, box


def norm(text):
    return "".join(re.findall(r"[a-z0-9]+", text.lower()))


def assess(asset, root, tessdata, font):
    source = root / asset["file"]
    original = source.read_bytes()
    if sha(original) != asset["sha256"]:
        raise ValueError(f"Asset digest mismatch: {source.name}")
    with tempfile.TemporaryDirectory(prefix="vectorstudio-published-") as temp:
        raster = source
        if source.suffix == ".svg":
            if sha(font.read_bytes()) != FONT_SHA256:
                raise ValueError("Reference font digest mismatch (DejaVu Sans Bold).")
            rendered = resvg_py.svg_to_bytes(svg_string=original.decode("utf-8"), skip_system_fonts=True,
                                            font_files=[str(font)], font_family="DejaVu Sans",
                                            sans_serif_family="DejaVu Sans")
            if sha(rendered) != asset["render_sha256"]:
                raise ValueError("Reference SVG rendering differs; use the pinned renderer and reference fonts.")
            raster = Path(temp) / "raster.png"
            raster.write_bytes(rendered)
        with Image.open(raster) as image:
            if list(image.size) != asset["dimensions"]:
                raise ValueError(f"Reference dimensions changed: {source.name}")
        output = Path(temp) / "layer.svg"
        scan = export_candidate_shapes(raster, output)
        candidates = list(ET.parse(output).getroot().find(SVG + "g")) if scan["candidates"] else []
        detection = [geometry(node) for node in candidates]
        pairs = sorted(((iou(expected, bounds), i, j)
                        for i, (_, target, *expected) in enumerate(asset["objects"])
                        for j, (kind, bounds) in enumerate(detection) if kind == target), reverse=True)
        matched, used = {}, set()
        for score, i, j in pairs:
            if score >= 0.5 and i not in matched and j not in used:
                matched[i] = j
                used.add(j)
        object_ids = {candidates[j].get("id"): asset["objects"][i][0] for i, j in matched.items()}
        predictions = {
            (object_ids.get(node.get("id")), object_ids.get(node.get("data-vs-from")),
             object_ids.get(node.get("data-vs-to")))
            for node in candidates if node.get("data-vs-from")
        }
        exact = []
        ocr = scan_labels(raster, language="eng", tessdata=tessdata)
        for expected, x1, y1, x2, y2 in asset["labels"]:
            words = []
            for row in ocr["labels"]:
                x, y, w, h = row["box"]
                if x1 <= x+w/2 <= x2 and y1 <= y+h/2 <= y2:
                    words.append(row["text"])
            if norm(" ".join(words)) == norm(expected):
                exact.append(expected)
        # Exact boxes are human-provided, not found automatically by the product.
        boxes = [(x1, y1, x2-x1, y2-y1) for _, x1, y1, x2, y2 in asset["labels"]]
        region_scan = scan_labels(raster, language="eng", tessdata=tessdata, regions=boxes)
        human_roi_exact = 0
        for expected, x1, y1, x2, y2 in asset["labels"]:
            words = [item["text"] for item in region_scan["labels"]
                     if x1 <= item["box"][0] < x2 and y1 <= item["box"][1] < y2]
            human_roi_exact += int(norm(expected) == norm(" ".join(words)))
        trace = Path(temp) / "trace.svg"
        report = trace_diagram(raster, trace, quality="style")["audit"]
        with Image.open(raster) as src, Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(trace)))) as out:
            if src.size != out.size:
                raise ValueError("Trace render dimensions do not match the source.")
            diff = np.abs(rgb_on_white(src) - rgb_on_white(out))
        fidelity = {"mae_rgb_0_255": round(float(diff.mean()), 3),
                    "pixel_pct_with_max_channel_error_gt_32": round(float(np.mean(diff.max(axis=2) > 32) * 100), 3),
                    "vector_nodes": report["vector_element_count"], "raster_nodes": report["raster_node_count"]}
    if source.read_bytes() != original:
        raise RuntimeError("Source was changed during benchmark.")
    return {
        "file": source.name,
        "visual_trace": fidelity,
        "objects": {"expected": len(asset["objects"]), "detected": len(candidates),
                    "matched": len(matched),
                    "missed_ids": [obj[0] for i, obj in enumerate(asset["objects"]) if i not in matched]},
        "links": {"expected": len(asset["links"]), "suggested": scan["linked_candidates"],
                  "matched": sum(tuple(link) in predictions for link in asset["links"])},
        "labels": {"expected": len(asset["labels"]), "exact": len(exact),
                   "ocr_words": len(ocr["labels"]), "human_region_diagnostic_exact": human_roi_exact},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path, help="folder containing the two exact originals")
    parser.add_argument("--held-out", action="store_true", help="measure the separate held-out WMF example")
    parser.add_argument("--tessdata", type=Path)
    parser.add_argument("--font", type=Path,
                        default=Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
    args = parser.parse_args()
    annotation = ANNOTATIONS.with_name("published_diagrams_heldout.json") if args.held_out else ANNOTATIONS
    samples = json.loads(annotation.read_text(encoding="utf-8"))
    print(json.dumps([assess(asset, args.assets, args.tessdata, args.font) for asset in samples],
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
