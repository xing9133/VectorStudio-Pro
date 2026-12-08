"""Standalone offline raster tracing with validated, atomic SVG publication."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from xml.dom import minidom

from PIL import Image, ImageOps

PRESETS = ("style", "balanced", "compact", "fidelity")
MAX_INPUT_PIXELS = 16_000_000
SUPPORTED = {"PNG", "JPEG"}


def _supply_missing_ids(svg: Path) -> None:
    # Only parses locally generated SVG, never arbitrary imported SVG or XML.
    from ._free_svg.validate_vector_svg import VECTOR_TAGS
    with minidom.parse(str(svg)) as doc:
        elements = doc.getElementsByTagName("*")
        occupied = {node.getAttribute("id") for node in elements}
        serial = 0
        for node in elements:
            if node.localName not in VECTOR_TAGS or node.getAttribute("id"):
                continue
            while True:
                serial += 1
                candidate = f"vs-object-{serial}"
                if candidate not in occupied:
                    break
            node.setAttribute("id", candidate)
            occupied.add(candidate)
        if serial:
            svg.write_bytes(doc.toxml(encoding="utf-8"))


def read_diagram(source: Path) -> Image.Image:
    """Read a size-limited diagram, normalizing EXIF orientation for display."""
    with Image.open(source) as image:
        if image.format not in SUPPORTED or getattr(image, "n_frames", 1) != 1:
            raise ValueError("only single-frame PNG and JPEG diagrams are supported")
        if image.width * image.height > MAX_INPUT_PIXELS:
            raise ValueError(f"diagram exceeds {MAX_INPUT_PIXELS} pixels")
        return ImageOps.exif_transpose(image).convert("RGBA")


def trace_diagram(source: Path, output: Path, *, quality: str = "style",
                  overwrite: bool = False) -> dict:
    """Trace a single-frame PNG/JPEG diagram; not for scientific source data."""
    if quality not in PRESETS:
        raise ValueError(f"unknown quality preset: {quality}")
    source = Path(source).resolve(strict=True)
    output = Path(output).absolute()
    if output.suffix.lower() != ".svg":
        raise ValueError("output must end in .svg")
    if source == output.resolve():
        raise ValueError("output cannot overwrite the source")
    if output.exists() and source.samefile(output):
        raise ValueError("output cannot alias the source")
    if not overwrite and (output.exists() or output.is_symlink()):
        raise FileExistsError(output)
    normalized = read_diagram(source)
    from ._free_svg.tracer import trace_file
    from ._free_svg.validate_vector_svg import audit_svg

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vectorstudio-", dir=output.parent) as tmp:
        png = Path(tmp) / "input.png"
        svg = Path(tmp) / "traced.svg"
        # Lossless PNG transport; avoid spending CPU on temporary compression.
        normalized.save(png,compress_level=1)
        trace_file(png, svg, quality=quality)
        _supply_missing_ids(svg)
        report = audit_svg(svg, strict_ids=True, allow_raster=False)
        if report["errors"]:
            raise RuntimeError(f"invalid traced SVG: {report['errors']}")
        report["file"] = str(output)
        if overwrite:
            os.replace(svg, output)
        else:
            # Atomic no-clobber publication, also on NTFS. Fail closed if unavailable.
            os.link(svg, output)
    return {"output": str(output), "quality": quality, "width": normalized.width,
            "height": normalized.height, "audit": report}
