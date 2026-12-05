"""Compare pinned isolated upstream runtimes through a common, local SVG contract."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
from time import perf_counter
import unicodedata

from defusedxml import ElementTree
import numpy as np
from PIL import Image
import resvg_py

from benchmarks.v2_corpus import generate

SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
SPECS = ("free_style", "free_fidelity", "cell_contour", "cell_precision", "cell_vtracer",
         "cell_ocr", "free_ocr", "cell_auto")
REVISIONS = {
    "Free-Svg": "a4902ec2a2150330458008d68d925b36364679fd",
    "cell-su7free": "79244920f94b127e87fb958ab1b7418b25e70500",
}

def metric(src, output, expected):
    root = ElementTree.parse(output).getroot()
    nodes = [(node.tag.rsplit("}", 1)[-1], node) for node in root.iter()]
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("not an SVG document")
    if any(tag in {"image", "script", "foreignObject"} for tag, _ in nodes):
        raise ValueError("rejected embedded bitmap or active SVG")
    texts = ["".join(n.itertext()).strip() for tag, n in nodes if tag == "text"]
    def normalize(s):
        return "".join(unicodedata.normalize("NFC", s).casefold().split())
    actual = {normalize(s) for s in texts}
    def rgb_white(image):
        rgba = image.convert("RGBA")
        base = Image.new("RGBA", rgba.size, "white")
        base.alpha_composite(rgba)
        return np.asarray(base.convert("RGB"), dtype=np.int16)
    with Image.open(src) as a, Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(output)))) as b:
        if a.size != b.size:
            raise ValueError(f"canvas mismatch: {a.size} vs {b.size}")
        delta = np.abs(rgb_white(a) - rgb_white(b))
    paths = [n.get("d", "") for t,n in nodes if t == "path"]
    return {"mae_rgb_0_255":round(float(delta.mean()), 4),
            "percent_max_channel_delta_gt32":round(float((delta.max(axis=2)>32).mean()*100), 4),
            "geometry_nodes":sum(t in SHAPES for t,_ in nodes),
            "path_command_letters":sum(len(re.findall(r"[MmZzLlHhVvCcSsQqTtAa]", p)) for p in paths),
            "live_text_nodes":len(texts),"bytes":output.stat().st_size,
            "labels_exact":sum(normalize(s) in actual for s in expected),
            "labels_expected":len(expected),"text_observed":texts}

def compare(args, row, spec):
    source = args.out / "corpus" / row["file"]
    target = args.out / "results" / spec / (source.stem + ".svg")
    target.parent.mkdir(parents=True, exist_ok=True)
    env = {k:v for k,v in os.environ.items() if k in
           {"PATH","HOME","LANG","LC_ALL","XDG_CACHE_HOME","SystemRoot","TMP","TEMP"}}
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    commands = []
    if spec.startswith("free_"):
        env.update(FREE_SVG_HOME=str(args.free_home), FREE_SVG_NO_SETUP="1")
        scripts = args.upstream/"Free-Svg/scripts"
        if spec == "free_ocr":
            work = target.parent / source.stem
            raw = work / "geometry.svg"
            commands += [
                [args.free_python, scripts/"prepare_ocr.py", "--input-image", source,
                 "--output-dir", work],
                [args.free_python, scripts/"free-svg.py", work/"text-free.png", raw,
                 "--quality", "style"],
            ]
            cmd = [args.free_python, scripts/"merge_live_text.py", "--input-svg", raw,
                   "--text-manifest", work/"text-manifest.json", "--output-svg", target]
        else:
            cmd = [args.free_python, scripts/"free-svg.py", source, target,
                   "--quality", spec.removeprefix("free_")]
    else:
        cmd = [args.cell_python, args.upstream/"cell-su7free/app.py",
               source, "-o", target, "--backend",
               "precision" if spec == "cell_ocr" else spec.removeprefix("cell_"),
               "--ai-mode", "off"]
        if spec == "cell_ocr":
            env["TESSDATA_PREFIX"] = str(args.tessdata)
            cmd += ["--ocr","--ocr-lang","chi_sim" if row["category"]=="hospital_zh" else "eng"]
    record = {"sample":source.name,"category":row["category"],"mode":spec}
    start = perf_counter()
    try:
        for invocation in [*commands, cmd]:
            result = subprocess.run(invocation, env=env, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=90, check=False)
            if result.returncode != 0:
                raise RuntimeError((result.stderr or result.stdout)[-900:])
        record["wall_seconds"] = round(perf_counter() - start, 3)
        record.update(metric(source, target, row["labels"]), status="ok")
    except Exception as exc:
        record.update(status="failed", error=f"{type(exc).__name__}: {exc}"[:1000])
    if hashlib.sha256(source.read_bytes()).hexdigest() != row["sha256"]:
        raise RuntimeError(f"source was modified: {source.name}")
    return record

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for opt in ("out","upstream","free-python","free-home","cell-python","latin-font","cjk-font"):
        p.add_argument("--"+opt, type=Path, required=True)
    p.add_argument("--tessdata", type=Path)
    p.add_argument("--modes", nargs="+", choices=SPECS, default=list(SPECS))
    p.add_argument("--workers",type=int, choices=[1,2,3,4],default=1)
    args=p.parse_args()
    for k,v in vars(args).items():
        if isinstance(v,Path):
            setattr(args,k,v.absolute())
    if "cell_ocr" in args.modes and not args.tessdata:
        p.error("--tessdata with eng and chi_sim is required for cell_ocr")
    for repo, pin in REVISIONS.items():
        checkout = args.upstream / repo
        actual = subprocess.check_output(["git","-C",checkout,"rev-parse","HEAD"],text=True).strip()
        tracked = subprocess.check_output(["git","-C",checkout,"status","--porcelain",
                                           "--untracked-files=no"],text=True).strip()
        if actual != pin or tracked:
            p.error(f"{repo}: expected unmodified {pin}, got {actual} ({tracked})")
    if args.out.exists():
        p.error("--out must not exist (no stale results or overwrite)")
    rows = generate(args.out/"corpus",args.latin_font,args.cjk_font)
    result = {"platform":platform.platform(),"python":platform.python_version(),
              "upstreams":REVISIONS, "workers":args.workers, "cases":[]}
    with ThreadPoolExecutor(args.workers) as pool:
        futures = [pool.submit(compare,args,row,mode) for row in rows for mode in args.modes]
        for job in futures:
            result["cases"].append(job.result())
    (args.out/"metrics.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",
                                         encoding="utf-8")
    bad = sum(r["status"] != "ok" for r in result["cases"])
    print(f"{len(result['cases'])-bad}/{len(result['cases'])} runs passed")
    return int(bad > 0)

if __name__=="__main__":
    raise SystemExit(main())
