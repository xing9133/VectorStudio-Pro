"""Opt-in, local cell-su7free adapter; no vendored runtime or AI calls."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
from PIL import Image
from xml.etree import ElementTree as ET

from .engine import read_diagram, _supply_missing_ids
from ._free_svg.validate_vector_svg import audit_svg

PIN = "79244920f94b127e87fb958ab1b7418b25e70500"
ENGINES = ("free-svg", "cell-precision", "cell-contour", "cell-precision-64")
MAX_SVG_BYTES = 64 * 1024 * 1024
URL = re.compile(r"url\(\s*['\"]?([^)'\"\s]+)", re.I)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def safe_svg(path):
    if path.stat().st_size > MAX_SVG_BYTES:
        raise ValueError("SVG exceeds safety size limit")
    data = path.read_bytes()
    if re.search(br"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", data, re.I):
        raise ValueError("SVG contains an unsupported external or XML declaration")
    root = ET.fromstring(data)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("Invalid SVG root")
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in {"script", "image", "foreignObject", "style", "link", "a", "animate", "set"}:
            raise ValueError(f"Unsupported SVG element: {tag}")
        for k, value in node.attrib.items():
            name = k.rsplit("}", 1)[-1].lower()
            if name.startswith("on") or (name in {"href", "src"} and not value.startswith("#")):
                raise ValueError("External or active SVG reference")
            if any(not match.startswith("#") for match in URL.findall(value)):
                raise ValueError("External SVG paint reference")


class LocalCellRuntime:
    def __init__(self, checkout, python):
        selected = Path(checkout).expanduser()
        if not selected.is_dir() or not (selected / "app.py").is_file():
            raise ValueError(f"Cell checkout must be the separate cell-su7free source folder containing app.py: {selected}")
        self.checkout = selected.resolve(strict=True)
        self.python = Path(python).absolute()
        if not self.python.is_file():
            raise ValueError(f"Cell runtime Python executable not found: {self.python}")
        self.env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "LANG", "LC_ALL",
            "HOME", "USERPROFILE", "PATHEXT", "COMSPEC"
        }}
        self.env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                        PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1",
                        OMP_NUM_THREADS="1")
        if (self.checkout / ".git").exists():
            if self.run(["git", "-C", self.checkout, "rev-parse", "HEAD"]).strip() != PIN:
                raise ValueError(f"cell-su7free checkout must be pinned to {PIN}")
            if self.run(["git", "-C", self.checkout, "status", "--porcelain",
                         "--untracked-files=normal"]).strip():
                raise ValueError("cell-su7free checkout has changes; use a clean pinned checkout")
            self.recovered=False
        else:
            from .cell_recovery import verify_tree
            verify_tree(self.checkout)
            self.recovered=True

    def run(self, command, *, cwd=None, env=None):
        try:
            r = subprocess.run([str(arg) for arg in command], cwd=cwd, env=env or self.env,
                               stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                               errors="replace", timeout=180)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Local cell-su7free operation timed out") from exc
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout or "Local engine failed")[-1500:])
        return r.stdout

    def render(self, source, output, backend):
        # Isolate the user configuration and remove all API credential variables.
        # The upstream CLI is explicitly instructed not to call AI or OCR.
        if self.recovered:
            from .cell_recovery import verify_tree
            verify_tree(self.checkout)
        palette=[]
        if backend=="precision-64":
            backend="precision";palette=["--colors","64"]
        if backend not in {"precision","contour"}:raise ValueError("Unknown Cell backend")
        with tempfile.TemporaryDirectory(prefix="vs-cell-home-") as folder:
            env = dict(self.env, HOME=folder, USERPROFILE=folder,
                       APPDATA=folder, LOCALAPPDATA=folder, XDG_CONFIG_HOME=folder,
                       XDG_CACHE_HOME=folder)
            command=[self.python, "-B", self.checkout / "app.py", source,
                     "-o", output, "--backend", backend, "--ai-mode", "off",
                     "--max-pixels", "16000000", *palette]
            try:
                self.run(command,cwd=folder,env=env)
            except RuntimeError as exc:
                # Only retry this specific upstream capacity error, once,
                # for a large 64-color source. Keep separate regions and all
                # existing output-size, canvas, native and timeout gates.
                if not palette or "Precision shape limit reached" not in str(exc):raise
                with Image.open(source) as im:
                    if im.width*im.height<2_000_000:raise exc
                if output.exists():output.unlink()
                self.run([*command,"--max-shapes","20000"],cwd=folder,env=env)


def trace_cell(source, output, *, runtime, engine="cell-precision", overwrite=False):
    if engine not in ENGINES[1:]:
        raise ValueError("Unknown cell-su7free engine")
    source = Path(source).resolve(strict=True)
    output = Path(output).absolute()
    if output.suffix.lower() != ".svg":
        raise ValueError("Output must end in .svg")
    if source == output.resolve() or (output.exists() and source.samefile(output)):
        raise ValueError("Output aliases source")
    if not overwrite and (output.exists() or output.is_symlink()):
        raise FileExistsError(output)
    before = digest(source)
    image = read_diagram(source)
    if digest(source) != before:
        raise ValueError("Source changed during import")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vs-cell-", dir=output.parent) as tmp:
        png, svg = Path(tmp) / "input.png", Path(tmp) / "result.svg"
        # Lossless temporary transport; reduce compression CPU work.
        image.save(png,compress_level=1)
        runtime.render(png, svg, engine.removeprefix("cell-"))
        if digest(source) != before:
            raise ValueError("Source changed during tracing")
        safe_svg(svg)
        _supply_missing_ids(svg)
        report = audit_svg(svg, strict_ids=True, allow_raster=False)
        if report["status"] != "PASS":
            raise ValueError(f"Invalid SVG: {report['errors']}")
        if report["view_box"] != [0, 0, image.width, image.height]:
            raise ValueError("Reconstructed SVG canvas differs from source")
        report["file"] = str(output)
        if overwrite:
            os.replace(svg, output)
        else:
            os.link(svg, output)
    return {"output": str(output), "engine": engine, "quality": "precision-64" if engine=="cell-precision-64" else "upstream",
            "width": image.width, "height": image.height, "audit": report}
