"""Optional local OCR and editable labels. Artwork is never erased or redrawn."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import monotonic
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps

from .engine import read_diagram
from ._free_svg.validate_vector_svg import audit_svg

LANGUAGES = ("eng", "chi_sim", "chi_sim+eng", "eng+chi_sim")
SCHEMA = "vectorstudio-labels/v1"
MAX_MANIFEST_BYTES = 2_000_000
MAX_LABELS = 4096
INVALID_XML_TEXT = re.compile(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]")


MAX_REGIONS = 16
REGION_PADDING = 10


def validate_regions(regions, size):
    if len(regions) > MAX_REGIONS:
        raise ValueError(f"Select at most {MAX_REGIONS} OCR regions.")
    boxes = []
    for box in regions:
        if not isinstance(box, (list, tuple)) or len(box) != 4 or not all(type(v) is int for v in box):
            raise ValueError("Region must be x,y,width,height in source pixels.")
        left, top, width, height = box
        if (min(left, top) < 0 or min(width, height) < 8 or
                left + width > size[0] or top + height > size[1]):
            raise ValueError("Region must be inside the source and at least 8 × 8 pixels.")
        for x, y, w, h in boxes:
            if max(left, x) < min(left + width, x + w) and max(top, y) < min(top + height, y + h):
                raise ValueError("OCR regions must not overlap; draw one larger area instead.")
        boxes.append((left, top, width, height))
    return boxes


def _map_region_labels(payload, crop_size, region):
    left, top, width, height = region
    labels = []
    pad = REGION_PADDING
    for label in _parse_tsv(payload, crop_size):
        x, y, w, h = label["box"]
        x1, y1 = max(0, x - pad), max(0, y - pad)
        x2, y2 = min(width, x+w-pad), min(height, y+h-pad)
        if x2 > x1 and y2 > y1:
            labels.append({**label, "box": [left+x1, top+y1, x2-x1, y2-y1]})
    return labels


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _output_path(path: Path, suffix: str, *protected: Path) -> Path:
    target = Path(path).absolute()
    if target.suffix.lower() != suffix:
        raise ValueError(f"Output must use a {suffix} suffix.")
    for source in protected:
        if target.resolve() == source.resolve() or (target.exists() and source.samefile(target)):
            raise ValueError("Output cannot replace an input.")
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    return target


def _write_new(target: Path, payload: bytes, *, validate=False):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vectorstudio-labels-", dir=target.parent) as work:
        staged = Path(work) / target.name
        staged.write_bytes(payload)
        if validate:
            result = audit_svg(staged, strict_ids=True, allow_raster=False)
            if result["errors"]:
                raise RuntimeError(f"SVG audit failed: {result['errors']}")
        os.link(staged, target)


def _call(program: str, *args: str, timeout=75):
    try:
        result = subprocess.run([program, *args], check=False, capture_output=True,
                                encoding="utf-8", errors="replace", timeout=timeout,
                                stdin=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Local OCR timed out.") from exc
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-1600:] or f"Tesseract failed ({result.returncode}).")
    return result.stdout


def _valid_label(label: dict, size: tuple[int, int]):
    if not isinstance(label, dict):
        raise ValueError("Each label must be an object.")
    text = label.get("text")
    box = label.get("box")
    if not isinstance(text, str) or not text.strip() or len(text) > 256 or INVALID_XML_TEXT.search(text):
        raise ValueError("Each label must contain 1–256 characters of valid single-line text.")
    if not isinstance(box, list) or len(box) != 4 or not all(type(i) is int for i in box):
        raise ValueError("Each box must be [left, top, width, height] as integers.")
    x, y, w, h = box
    if min(x, y) < 0 or min(w, h) < 1 or x + w > size[0] or y + h > size[1]:
        raise ValueError("Label box is outside the source canvas.")
    return text.strip(), (x, y, w, h)


def _parse_tsv(payload: str, size: tuple[int, int]):
    rows = csv.DictReader(io.StringIO(payload), delimiter="\t", quoting=csv.QUOTE_NONE)
    columns = {"level", "left", "top", "width", "height", "conf", "text"}
    if not columns.issubset(rows.fieldnames or []):
        raise RuntimeError("Unexpected Tesseract TSV output.")
    labels = []
    for row in rows:
        if row["level"] != "5" or not (row["text"] or "").strip():
            continue
        try:
            confidence = float(row["conf"])
            if not math.isfinite(confidence) or not 0 <= confidence <= 100:
                continue
            item = {"text": row["text"].strip(), "confidence": round(confidence, 2),
                    "box": [int(row[key]) for key in ("left", "top", "width", "height")]}
            _valid_label(item, size)
        except (TypeError, ValueError):
            continue
        labels.append(item)
        if len(labels) > MAX_LABELS:
            raise RuntimeError("Too many OCR labels; use a smaller crop of the diagram.")
    return labels


def recognize_labels(source: Path, output: Path, *, language="eng", tessdata: Path | None = None, regions=()):
    source = Path(source).resolve(strict=True)
    output = _output_path(output, ".json", source)
    manifest = scan_labels(source, language=language, tessdata=tessdata, regions=regions)
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(payload) > MAX_MANIFEST_BYTES:
        raise ValueError("OCR manifest is too large.")
    _write_new(output, payload)
    return {"output": str(output), "labels": len(manifest["labels"]), "reviewed": False}


def scan_labels(source: Path, *, language="eng", tessdata: Path | None = None, regions=()):
    """Return a draft in memory; the desktop never saves a manifest by default."""
    if language not in LANGUAGES:
        raise ValueError("Choose a supported OCR language combination.")
    source = Path(source).resolve(strict=True)
    digest = _digest(source)
    image = read_diagram(source)
    boxes = validate_regions(regions, image.size)
    deadline = monotonic() + 100
    executable = shutil.which("tesseract")
    if not executable:
        raise RuntimeError("Install Tesseract 5 locally and add it to PATH; the app does not download OCR files.")
    options = []
    if tessdata is not None:
        location = Path(tessdata).resolve(strict=True)
        if not location.is_dir():
            raise ValueError("Tessdata must be a directory.")
        options = ["--tessdata-dir", str(location)]
    languages = _call(executable, "--list-langs", *options).splitlines()
    missing = set(language.split("+")) - {line.strip() for line in languages[1:]}
    if missing:
        raise RuntimeError("Missing locally provisioned language data: " + ", ".join(sorted(missing)))
    rgba = Image.new("RGBA", image.size, "white")
    rgba.alpha_composite(image)
    labels = []
    with tempfile.TemporaryDirectory(prefix="vectorstudio-ocr-") as work:
        png = Path(work) / "scan.png"
        for box in boxes or [None]:
            if box is not None:
                x, y, w, h = box
                frame = ImageOps.expand(rgba.crop((x, y, x+w, y+h)).convert("RGB"),
                                        border=REGION_PADDING, fill="white")
            else:
                frame = rgba.convert("RGB")
            frame.save(png)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise RuntimeError("Local OCR timed out.")
            result = _call(executable, str(png), "stdout", *options,
                           "-l", language, "--oem", "1", "--psm", "6" if box else "11",
                           "-c", "tessedit_create_tsv=1", timeout=min(75, remaining))
            labels.extend(_map_region_labels(result, frame.size, box) if box else _parse_tsv(result, image.size))
            if len(labels) > MAX_LABELS:
                raise RuntimeError("Too many OCR labels; select smaller text regions.")
    if _digest(source) != digest:
        raise RuntimeError("Source changed during OCR; rerun with a stable file.")
    result = {"schema": SCHEMA, "reviewed": False, "language": language,
              "source": {"sha256": digest, "width": image.width, "height": image.height},
              "labels": labels}
    if boxes:
        result["regions"] = [list(box) for box in boxes]
    return result


def export_label_layer(source: Path, manifest: Path, output: Path):
    """Export only reviewed text as a transparent standalone SVG layer."""
    source = Path(source).resolve(strict=True)
    manifest = Path(manifest).resolve(strict=True)
    output = _output_path(output, ".svg", source, manifest)
    with manifest.open("rb") as stream:
        payload = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(payload) > MAX_MANIFEST_BYTES:
        raise ValueError("OCR manifest is too large.")
    return write_label_layer(source, json.loads(payload.decode("utf-8-sig")), output)


def write_label_layer(source: Path, data: dict, output: Path):
    """Validate a reviewed draft and safely publish a separate native text layer."""
    source = Path(source).resolve(strict=True)
    output = _output_path(output, ".svg", source)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("reviewed") is not True:
        raise ValueError("Review and correct the labels before setting reviewed to true.")
    digest = _digest(source)
    size = read_diagram(source).size
    record = data.get("source")
    if not isinstance(record, dict) or (record.get("sha256"), record.get("width"), record.get("height")) != (digest, *size):
        raise ValueError("Manifest does not match this source image.")
    labels = data.get("labels")
    if not isinstance(labels, list) or not 1 <= len(labels) <= MAX_LABELS:
        raise ValueError("No reviewed labels, or the label limit was exceeded.")
    if _digest(source) != digest:
        raise RuntimeError("Source changed during label export.")
    width, height = size
    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg",
                            "width": str(width), "height": str(height),
                            "viewBox": f"0 0 {width} {height}"})
    group = ET.SubElement(svg, "g", {"id": "vs-reviewed-labels", "fill": "#1b2631",
                                    "font-family": "Noto Sans CJK SC, Microsoft YaHei, sans-serif"})
    for i, label in enumerate(labels, start=1):
        text, (x, y, _, h) = _valid_label(label, size)
        node = ET.SubElement(group, "text", {"id": f"vs-label-{i}", "x": str(x),
                                           "y": str(y + round(0.88 * h)),
                                           "font-size": str(max(1, round(1.2 * h))),
                                           "xml:space": "preserve"})
        node.text = text
    _write_new(output, ET.tostring(svg, encoding="UTF-8", xml_declaration=True), validate=True)
    return {"output": str(output), "labels": len(labels), "reviewed": True, "layer_only": True}
