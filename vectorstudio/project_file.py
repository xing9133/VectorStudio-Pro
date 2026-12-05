"""Portable, bounded editor snapshots. No credentials, absolute paths or code."""
from __future__ import annotations
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image
from .svg_document import SVGDocument
from .cell_engine import MAX_SVG_BYTES

SCHEMA="vectorstudio-project/1"
SUFFIX=".vsproj"
LIMITS={"manifest.json":65536,"reference.png":70*1024*1024,"document.svg":MAX_SVG_BYTES}

def sha(data):return hashlib.sha256(data).hexdigest()

def save_project(path,original,doc):
    path=Path(path).absolute()
    if path.suffix.lower()!=SUFFIX or path.exists() or path.is_symlink():
        raise ValueError("Choose a new .vsproj file (no overwrite)")
    if original.width*original.height>16_000_000:
        raise ValueError("Reference image exceeds pixel limit")
    with tempfile.TemporaryDirectory(prefix=".vs-project-",dir=path.parent) as tmp:
        stage=Path(tmp);svg=stage/"document.svg";doc.export(svg)
        buf=io.BytesIO();original.convert("RGBA").save(buf,format="PNG")
        assets={"reference.png":buf.getvalue(),"document.svg":svg.read_bytes()}
        if any(len(data)>LIMITS[name] for name,data in assets.items()):
            raise ValueError("Project asset exceeds size limit")
        manifest={"schema":SCHEMA,"sha256":{name:sha(data) for name,data in assets.items()}}
        target=stage/"project.vsproj"
        with ZipFile(target,"w",compression=ZIP_DEFLATED) as z:
            z.writestr("manifest.json",json.dumps(manifest))
            for name,data in assets.items():z.writestr(name,data)
        os.link(target,path)
    return path

def load_project(path):
    path=Path(path)
    if path.stat().st_size>sum(LIMITS.values())+1024*1024:
        raise ValueError("Project exceeds size limit")
    with ZipFile(path) as z:
        items=z.infolist()
        if len(items)!=len(LIMITS) or set(i.filename for i in items)!=set(LIMITS):
            raise ValueError("Unexpected or duplicate project entries")
        if any(i.file_size>LIMITS[i.filename] or i.flag_bits&1 for i in items):
            raise ValueError("Invalid project asset size or encrypted entry")
        # Never extract ZIP paths to the filesystem.
        data={name:z.read(name) for name in LIMITS}
    manifest=json.loads(data["manifest.json"].decode("utf-8"))
    if not isinstance(manifest,dict) or manifest.get("schema")!=SCHEMA:
        raise ValueError("Unsupported project version")
    if manifest.get("sha256")!={name:sha(data[name]) for name in ("reference.png","document.svg")}:
        raise ValueError("Project integrity check failed")
    with Image.open(io.BytesIO(data["reference.png"])) as image:
        if image.format!="PNG" or image.width*image.height>16_000_000 or getattr(image,"n_frames",1)!=1:
            raise ValueError("Invalid project reference")
        original=image.convert("RGBA")
    with tempfile.TemporaryDirectory() as tmp:
        svg=Path(tmp)/"document.svg";svg.write_bytes(data["document.svg"])
        doc=SVGDocument(svg)
    return original,doc
