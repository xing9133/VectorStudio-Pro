"""Optional, locally reviewed PNG text restoration. No runtime is downloaded."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from PIL import Image

from .engine import MAX_INPUT_PIXELS, PRESETS, trace_diagram
from .cell_engine import ENGINES, LocalCellRuntime, trace_cell, safe_svg

PIN = "a4902ec2a2150330458008d68d925b36364679fd"
MAX_MANIFEST = 8 * 1024 * 1024
SCHEMA = "vectorstudio-ocr-review/1"
SVG = "{http://www.w3.org/2000/svg}"

def _digest(path):
    with path.open("rb") as inp:
        return hashlib.file_digest(inp, "sha256").hexdigest()

def _identity(source):
    with Image.open(source) as img:
        if img.format != "PNG" or getattr(img, "n_frames", 1) != 1:
            raise ValueError("OCR review requires a single-frame PNG diagram")
        if img.width * img.height > MAX_INPUT_PIXELS:
            raise ValueError("diagram exceeds the input pixel limit")
        return {"source_canvas":{"width":img.width,"height":img.height},
                "source_sha256":_digest(source)}

def _json(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_MANIFEST + 1)
    if len(data) > MAX_MANIFEST:
        raise ValueError("OCR manifest exceeds the size limit")
    obj = json.loads(data.decode("utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    return obj

def _publish(temp, destination):
    # Exclusive atomic publication, including existing symlinks/hardlinks.
    os.link(temp, destination)

class LocalRuntime:
    """Point to a separately installed, audited upstream checkout and runtime."""
    def __init__(self, checkout, home, python):
        self.checkout = Path(checkout).resolve(strict=True)
        self.python = Path(python).absolute()  # Do not resolve virtualenv symlinks.
        home = Path(home).resolve(strict=True)
        if not self.python.is_file() or not home.is_dir():
            raise ValueError("provide an existing Python executable and Free-Svg runtime")
        self.env = {k: v for k,v in os.environ.items() if k in {
            "PATH","HOME","LANG","LC_ALL","SystemRoot","WINDIR","TMP","TEMP","XDG_CACHE_HOME"
        }}
        self.env.update(FREE_SVG_HOME=str(home), FREE_SVG_NO_SETUP="1",
                        PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                        OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
        if self._run(["git","-C",self.checkout,"rev-parse","HEAD"]).strip() != PIN:
            raise ValueError(f"Free-Svg checkout must be pinned to {PIN}")
        if self._run(["git","-C",self.checkout,"status","--porcelain","--",
                      "scripts","requirements.txt","requirements.lock"]).strip():
            raise ValueError("Free-Svg scripts/dependencies differ from the audited checkout")

    def _run(self, args):
        result = subprocess.run(args, env=self.env, timeout=180, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        if result.returncode:
            raise ValueError((result.stderr or result.stdout or "local OCR tool failed")[-1400:])
        return result.stdout

    def prepare(self, source, work, reviewed=None):
        args = [self.python, self.checkout/"scripts/prepare_ocr.py",
                "--input-image",source,"--output-dir",work]
        if reviewed:
            args += ["--reviewed-manifest",reviewed]
        self._run(args)

    def merge(self, raw, manifest, result):
        self._run([self.python,self.checkout/"scripts/merge_live_text.py",
                   "--input-svg",raw,"--text-manifest",manifest,"--output-svg",result])

def _write_json(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                    encoding="utf-8")

def _approved(doc, identity):
    if doc.get("review_schema") != SCHEMA or any(doc.get(k) != v for k,v in identity.items()):
        raise ValueError("review manifest does not match this source PNG")
    rows = doc.get("text_elements")
    if not isinstance(rows,list) or len(rows) > 4000:
        raise ValueError("invalid review rows")
    approved, seen = [], set()
    for row in rows:
        if not isinstance(row,dict) or type(row.get("approved")) is not bool:
            raise ValueError("every candidate needs approved: true or false")
        if not row["approved"]:
            continue
        key, label = row.get("id"), row.get("content")
        if not isinstance(key,str) or not re.fullmatch(r"ocr-[0-9]{3,}", key) or key in seen:
            raise ValueError("invalid or duplicate OCR label ID")
        if not isinstance(label,str) or not label.strip() or len(label)>512 or any(
            ord(c)<32 for c in label
        ):
            raise ValueError("approved text must be one nonempty line (max 512 characters)")
        box = row.get("ocr_polygon")
        if (not isinstance(box,list) or len(box)!=4 or
                any(not isinstance(pair,list) or len(pair)!=2 for pair in box) or
                any(type(x) not in (int,float) or not math.isfinite(x) for pair in box for x in pair)):
            raise ValueError("invalid OCR polygon")
        seen.add(key)
        from .text_table import validate_format
        validate_format(row.get("vs_text_style",{}))
        curated = {k:v for k,v in row.items() if k not in {"approved","refit","manual","alternatives","suggestion_sources","vs_text_style"}}
        # Manual boxes lack stored text geometry; the upstream OCR tool fits
        # the baseline/font from the actual original ink, never invented pixels.
        if row.get("manual") is True:
            curated["refit"] = True
        approved.append(curated)
    if not approved:
        raise ValueError("no labels approved; review each candidate before exporting")
    return approved

def detect(source, output, runtime):
    identity = _identity(source)
    with TemporaryDirectory(prefix=".vs-review-", dir=output.parent) as tmp:
        work = Path(tmp)
        runtime.prepare(source, work)
        doc = _json(work/"text-manifest.json")
        if any(doc.get(k) != v for k,v in identity.items()) or _digest(source) != identity["source_sha256"]:
            raise ValueError("source changed during OCR")
        rows = doc.get("text_elements")
        if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):
            raise ValueError("OCR returned an invalid manifest")
        for row in rows:
            row["approved"] = False
        doc["review_schema"] = SCHEMA
        candidate = work/"review.json"
        _write_json(candidate,doc)
        _publish(candidate,output)
    return {"output":str(output),"candidates":len(rows),"approved":0}

def add_manual_label(doc, text, box):
    """Add an unapproved missed text candidate in source pixel coordinates."""
    if doc.get("review_schema") != SCHEMA:
        raise ValueError("Open a reviewed OCR document first")
    if not isinstance(text, str) or not text.strip() or len(text) > 512 or any(ord(c) < 32 for c in text):
        raise ValueError("Label must be one nonempty line of at most 512 characters")
    if len(box) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in box):
        raise ValueError("Use x,y,width,height in source pixels")
    x, y, w, h = box
    canvas = doc["source_canvas"]
    if min(w,h) < 2 or min(x,y) < 0 or x+w > canvas["width"] or y+h > canvas["height"]:
        raise ValueError("Text box must be inside the original canvas")
    rows = doc["text_elements"]
    if len(rows) >= 4000:
        raise ValueError("Too many labels")
    used = {row.get("id") for row in rows}
    serial = 1
    while f"ocr-{serial:03d}" in used:
        serial += 1
    row = {"id": f"ocr-{serial:03d}", "content": text, "approved": False,
           "manual": True, "ocr_confidence": 0.0,
           "ocr_polygon": [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}
    rows.append(row)
    return row


def apply(source, review, output, runtime, quality="style", *, engine="free-svg", cell_runtime=None, cleaner=None, professional=None, fit_typography=False, flat_repair=False, protect_outside=False):
    from .fusion import ENGINE as FUSION_ENGINE
    if engine not in (*ENGINES,"xiaomiao",FUSION_ENGINE):
        raise ValueError("Unknown tracing engine")
    if engine=="xiaomiao" and professional is None:
        raise ValueError("Professional service requires separate explicit authorization")
    if engine in ENGINES[1:] and cell_runtime is None:
        raise ValueError("Configure the local cell-su7free runtime before preview")
    identity = _identity(source)
    doc = _json(review)
    approved = _approved(doc,identity)
    with TemporaryDirectory(prefix=".vs-restore-", dir=output.parent) as tmp:
        work = Path(tmp)
        curated = work/"approved.json"
        _write_json(curated,{"schema_version":"1.0",**identity,"text_elements":approved})
        runtime.prepare(source,work,curated)
        raw, final = work/"geometry.svg", work/"diagram.svg"
        cleaned = work/"text-free.png"
        edit_report = None
        billing = None
        fusion_report = None
        flat_report = None
        protection=None
        if flat_repair:
            if cleaner is not None:raise ValueError("Choose flat repair or AI edit, not both")
            from .flat_repair import repair
            candidate=work/"flat-cleaned.png"
            flat_report=repair(source,cleaned,candidate,approved)
            cleaned=candidate
        if cleaner is not None:
            if _identity(source) != identity:
                raise ValueError("Source changed before image edit")
            candidate = work/"ai-cleaned.png"
            edit_report = cleaner(source,cleaned,candidate,approved)
            cleaned = candidate
        if protect_outside:
            from .text_mask import protect
            guarded=work/"guarded-cleaned.png"
            protection=protect(source,cleaned,guarded,approved)
            cleaned=guarded
        if engine == "free-svg":
            trace_diagram(cleaned,raw,quality=quality)
        elif engine==FUSION_ENGINE:
            from .fusion import reconstruct
            fusion_report=reconstruct(cleaned,raw,cell_runtime=cell_runtime)["fusion"]
        elif engine=="xiaomiao":
            from .professional import trace_professional
            billing=trace_professional(cleaned,raw,professional)["billing"]
        else:
            trace_cell(cleaned,raw,runtime=cell_runtime,engine=engine)
        runtime.merge(raw,work/"text-manifest.json",final)
        typography=None
        if fit_typography:
            from .text_fit import calibrate
            typography=calibrate(source,final,approved)
        from .text_table import apply_ocr_formats
        # Explicit formatting is applied after all automatic fitting, so a
        # user override cannot silently be replaced by a later font fit.
        apply_ocr_formats(final,[row for row in doc["text_elements"] if row["approved"]])
        if engine != "free-svg":
            safe_svg(final)
        from ._free_svg.validate_vector_svg import audit_svg
        report = audit_svg(final,strict_ids=True,allow_raster=False)
        if report["errors"]:
            raise ValueError(f"invalid restored SVG: {report['errors']}")
        elems = list(ET.parse(final).iter(SVG+"text"))
        expected = {row["id"]:row["content"] for row in approved}
        observed = {el.get("id"):"".join(el.itertext()) for el in elems}
        if expected != observed or len(elems) != len(expected):
            raise ValueError("restored editable text does not exactly match reviewed labels")
        if _digest(source) != identity["source_sha256"]:
            raise ValueError("source changed during OCR")
        _publish(final,output)
    return {"output":str(output),"restored_labels":len(approved),"engine":engine,"ai_edit":edit_report,"professional_billing":billing,"fusion":fusion_report,"typography":typography,"flat_repair":flat_report,"mask_protection":protection}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--free-checkout",type=Path,required=True)
    parser.add_argument("--free-home",type=Path,required=True)
    parser.add_argument("--free-python",type=Path,default=Path(sys.executable))
    sub = parser.add_subparsers(dest="operation",required=True)
    for name in ("detect","apply"):
        cmd = sub.add_parser(name)
        cmd.add_argument("source",type=Path)
        cmd.add_argument("output",type=Path)
        cmd.add_argument("--input-kind",choices=["diagram"],required=True,
                         help="confirm a diagram, never a raw experimental or clinical image")
        if name=="detect":
            cmd.add_argument("--tiled",action="store_true")
            cmd.add_argument("--tile",type=int,default=1024)
            cmd.add_argument("--overlap",type=int,default=192)
        if name=="apply":
            cmd.add_argument("--review",type=Path,required=True)
            cmd.add_argument("--quality",choices=PRESETS,default="style")
            cmd.add_argument("--engine",choices=(*ENGINES,"xiaomiao","auto-fusion"),default="free-svg")
            cmd.add_argument("--allow-professional-upload",action="store_true")
            cmd.add_argument("--fit-typography",action="store_true")
            cmd.add_argument("--flat-repair",action="store_true")
            cmd.add_argument("--protect-outside",action="store_true")
            cmd.add_argument("--cell-checkout",type=Path)
            cmd.add_argument("--cell-python",type=Path)
            cmd.add_argument("--ai-edit-model")
            cmd.add_argument("--ai-base-url",default="https://api.openai.com/v1")
            cmd.add_argument("--allow-ai-edit-upload",action="store_true")
    args = parser.parse_args(argv)
    try:
        suffix = ".json" if args.operation == "detect" else ".svg"
        if args.output.suffix.lower() != suffix:
            raise ValueError(f"output must end in {suffix}")
        if args.output.exists() or args.output.is_symlink():
            raise FileExistsError(args.output)
        runtime = LocalRuntime(args.free_checkout,args.free_home,args.free_python)
        if args.operation=="detect":
            if args.tiled:
                from .tiled_ocr import detect_tiled
                result=detect_tiled(args.source,args.output,runtime,tile=args.tile,overlap=args.overlap)
            else:result = detect(args.source,args.output,runtime)
        else:
            cell_runtime = None
            if args.engine=="auto-fusion" and bool(args.cell_checkout)!=bool(args.cell_python):
                raise ValueError("Provide both optional Cell runtime paths or neither")
            if args.engine in ENGINES[1:] or (args.engine=="auto-fusion" and args.cell_checkout):
                if not args.cell_checkout or not args.cell_python:
                    raise ValueError("Cell engine requires --cell-checkout and --cell-python")
                cell_runtime = LocalCellRuntime(args.cell_checkout,args.cell_python)
            cleaner = None
            if args.ai_edit_model:
                from .ai_edit import MaskedCleaner
                from .ai_vision import VisionConfig
                cleaner=MaskedCleaner(VisionConfig(args.ai_base_url,args.ai_edit_model,240),
                                      os.environ.get("VECTORSTUDIO_AI_KEY",""),
                                      consent=args.allow_ai_edit_upload)
            professional=None
            if args.engine=="xiaomiao":
                from .professional import XiaomiaoClient
                professional=XiaomiaoClient(os.environ.get("VECTORSTUDIO_XIAOMIAO_KEY",""),consent=args.allow_professional_upload)
            result = apply(args.source,args.review,args.output,runtime,args.quality,
                           engine=args.engine,cell_runtime=cell_runtime,cleaner=cleaner,professional=professional,fit_typography=args.fit_typography,flat_repair=args.flat_repair,protect_outside=args.protect_outside)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"vectorstudio OCR: {error}",file=sys.stderr)
        return 1
    print(json.dumps(result,ensure_ascii=False))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
