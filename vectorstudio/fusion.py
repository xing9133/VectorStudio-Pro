"""Offline candidate ranking, not semantic verification or pixel blending.

Every candidate is rendered at the original canvas, compared on both white
and dark backgrounds and audited for actual vector elements. Only the winning
complete SVG is published. No image/model upload or automatic paid calls.
"""
from __future__ import annotations

import hashlib
import io
import math
import os
from pathlib import Path
import re
import shutil
import time
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image
from skimage.color import rgb2lab, deltaE_ciede2000
from skimage.metrics import structural_similarity
from skimage.filters import sobel

from .engine import read_diagram, trace_diagram
from .cell_engine import trace_cell,safe_svg
from ._free_svg.validate_vector_svg import audit_svg

from .engine_ids import FUSION_ENGINE as ENGINE
MAX_METRIC_SIDE=1200
MAX_HEATMAP_SIDE=1800

def sha(path):
    with Path(path).open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()

def composite(im,bg):
    base=Image.new("RGBA",im.size,bg)
    base.alpha_composite(im.convert("RGBA"))
    return base.convert("RGB")

def render_svg(path):
    import resvg_py
    safe_svg(Path(path))
    with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(path)))) as im:
        return im.convert("RGBA")

def paired(reference,candidate,max_side):
    if reference.size!=candidate.size:raise ValueError("Candidate canvas differs from source")
    scale=min(1,max_side/max(reference.size))
    size=tuple(max(1,round(v*scale)) for v in reference.size)
    return tuple(im.convert("RGBA").resize(size,Image.Resampling.LANCZOS) for im in (reference,candidate))

def metrics(reference,candidate):
    ref,can=paired(reference,candidate,MAX_METRIC_SIDE)
    errors=[];similar=[];edges=[];colors=[];p95=[];foreground=[]
    for bg in ("white","#222222"):
        a=np.asarray(composite(ref,bg),dtype=np.float32)/255
        b=np.asarray(composite(can,bg),dtype=np.float32)/255
        delta=np.abs(a-b)
        errors.append(float(delta.mean()))
        n=min(a.shape[:2]);window=min(7,n if n%2 else n-1)
        if window>=3:
            similar.append(float(structural_similarity(a,b,channel_axis=2,data_range=1,win_size=window)))
        else:similar.append(1-float(delta.mean()))
        ga=a@np.array([.2126,.7152,.0722],dtype=np.float32)
        gb=b@np.array([.2126,.7152,.0722],dtype=np.float32)
        ea,eb=sobel(ga),sobel(gb)
        edge_mask=(ea>.03)|(eb>.03)
        edges.append(float(np.abs(ea-eb)[edge_mask].mean()) if edge_mask.any() else 0.)
        de=deltaE_ciede2000(rgb2lab(a),rgb2lab(b))
        colors.append(float(de.mean()));p95.append(float(np.percentile(de,95)))
        # Color difference on non-background pixels, not only white canvas.
        # Use the four corner median as a background estimate; diagnostic only.
        bg_a=np.median([a[0,0],a[0,-1],a[-1,0],a[-1,-1]],axis=0)
        bg_b=np.median([b[0,0],b[0,-1],b[-1,0],b[-1,-1]],axis=0)
        fg=(np.max(np.abs(a-bg_a),axis=2)>.06)|(np.max(np.abs(b-bg_b),axis=2)>.06)
        foreground.append(float(delta[fg].mean()) if fg.any() else float(delta.mean()))
    alpha=float(np.abs(np.asarray(ref.getchannel("A"),dtype=np.float32)-np.asarray(can.getchannel("A"),dtype=np.float32)).mean()/255)
    # Fixed heuristic, not a probability of correct reconstruction.
    loss=.30*np.mean(errors)+.25*np.mean(foreground)+.20*(1-np.clip(np.mean(similar),0,1))+.15*np.mean(edges)+.08*np.mean(colors)/100+.02*alpha
    return {"rgb_mae":round(float(np.mean(errors))*255,6),"ssim":round(float(np.mean(similar)),6),
            "foreground_mae":round(float(np.mean(foreground))*255,6),"edge_mae":round(float(np.mean(edges)),6),
            "delta_e00_mean":round(float(np.mean(colors)),6),"delta_e00_p95":round(float(np.mean(p95)),6),
            "alpha_mae":round(alpha*255,6),"visual_loss":round(float(loss),9),
            "metric_size":list(ref.size)}

def full_resolution_metrics(reference,candidate):
    """Unscaled white-background RGB SSIM and MAE; bounded memory via row strips.

    SSIM uses the same 7x7 window as skimage's default. Six overlapping
    halo rows preserve exact window support at strip boundaries.
    """
    if reference.size!=candidate.size:raise ValueError("Candidate canvas differs from source")
    w,h=reference.size
    if w*h>16_000_000:raise ValueError("Full-resolution evaluation exceeds 16MP")
    a=np.asarray(composite(reference,"white"))
    b=np.asarray(composite(candidate,"white"))
    if min(w,h)<7:
        e=float(np.abs(a.astype(np.int16)-b.astype(np.int16)).mean())
        window=min(w,h);window-=1-window%2
        s=float(structural_similarity(a,b,channel_axis=2,data_range=255,win_size=window)) if window>=3 else 1-e/255
        return {"full_resolution_rgb_ssim":s,"full_resolution_rgb_mae":e,"full_resolution_size":[w,h]}
    total=0.;count=0;absolute=0
    for y in range(0,h,128):
        stop=min(h,y+128)
        absolute+=int(np.abs(a[y:stop].astype(np.int16)-b[y:stop].astype(np.int16)).sum(dtype=np.int64))
        top,bottom=max(3,y),min(h-3,stop)
        if bottom<=top:continue
        aa=a[top-3:bottom+3];bb=b[top-3:bottom+3]
        _,ss=structural_similarity(aa,bb,channel_axis=2,data_range=255,full=True,win_size=7)
        central=ss[3:-3,3:-3]
        total+=float(central.sum(dtype=np.float64));count+=central.size
    return {"full_resolution_rgb_ssim":total/count,"full_resolution_rgb_mae":absolute/(w*h*3),
            "full_resolution_size":[w,h]}

def heatmap(reference,candidate):
    a,b=paired(reference,candidate,MAX_HEATMAP_SIDE)
    # Show worst channel change on either background, and opacity difference.
    def err(bg):
        x=np.asarray(composite(a,bg),dtype=np.int16)
        y=np.asarray(composite(b,bg),dtype=np.int16)
        return np.abs(x-y).max(axis=2)
    alpha=np.abs(np.asarray(a.getchannel("A"),dtype=np.int16)-np.asarray(b.getchannel("A"),dtype=np.int16))
    d=np.maximum(np.maximum(err("white"),err("#222222")),alpha)/255
    # 0 white; increasing differences warm up to red; same scale for every image.
    out=np.stack((np.ones_like(d),1-d,1-d),axis=2)
    return Image.fromarray(np.round(out*255).astype(np.uint8),"RGB")

def assess(reference,path):
    path=Path(path);safe_svg(path)
    audit=audit_svg(path,strict_ids=True,allow_raster=False)
    if audit["status"]!="PASS" or audit["view_box"]!=[0,0,*reference.size]:
        raise ValueError("Invalid candidate SVG or canvas")
    root=ET.parse(path).getroot()
    # Avoid huge declared viewport allocations before renderer is called.
    for key,expected in zip(("width","height"),reference.size):
        raw=root.get(key)
        if raw is not None and (not re.fullmatch(r"\d+(?:\.\d+)?(?:px)?",raw) or abs(float(raw.removesuffix("px"))-expected)>1e-6):
            raise ValueError("Candidate viewport differs")
    rendered=render_svg(path)
    facts=metrics(reference,rendered)
    cmds=sum(len(re.findall(r"[MmZzLlHhVvCcSsQqTtAa]",n.get("d",""))) for n in root.iter() if n.tag.rsplit("}",1)[-1]=="path")
    facts.update(vector_elements=audit["vector_element_count"],path_commands=cmds,
                 svg_bytes=path.stat().st_size,live_text_nodes=audit["counts"].get("text",0))
    return facts,audit

def choose(rows):
    accepted=[r for r in rows if r.get("status")=="ok"]
    if not accepted:raise RuntimeError("No valid Auto Fusion candidate")
    best=min(r["visual_loss"] for r in accepted)
    # Only trade complexity for fidelity within an absolute 0.001 loss margin.
    near=[r for r in accepted if r["visual_loss"]<=best+.001]
    return min(near,key=lambda r:(r["path_commands"],r["vector_elements"],r["svg_bytes"],r["visual_loss"],r["candidate"]))

def reconstruct(source,output,*,cell_runtime=None,overwrite=False):
    source,output=Path(source).resolve(strict=True),Path(output).absolute()
    if output.suffix.lower()!=".svg" or output.resolve()==source or (output.exists() and source.samefile(output)):
        raise ValueError("Choose a separate SVG output")
    if not overwrite and (output.exists() or output.is_symlink()):raise FileExistsError(output)
    before=sha(source);reference=read_diagram(source)
    if sha(source)!=before:raise ValueError("Source changed during import")
    output.parent.mkdir(parents=True,exist_ok=True)
    rows=[]
    with TemporaryDirectory(prefix=".vs-fusion-",dir=output.parent) as tmp:
        folder=Path(tmp);png=folder/"input.png";reference.save(png)
        candidates=[("free-style","free-svg","style"),("free-fidelity","free-svg","fidelity")]
        if cell_runtime is not None:candidates.extend([("cell-precision","cell-precision",None),("cell-contour","cell-contour",None)])
        files={}
        for name,engine,quality in candidates:
            path=folder/(name+".svg");start=time.monotonic()
            row={"candidate":name,"engine":engine}
            try:
                if engine=="free-svg":trace_diagram(png,path,quality=quality)
                else:trace_cell(png,path,runtime=cell_runtime,engine=engine)
                facts,_=assess(reference,path)
                row.update(facts,status="ok");files[name]=path
            except (OSError,RuntimeError,ValueError,ET.ParseError) as exc:
                row.update(status="rejected",reason=str(exc).splitlines()[0][:300])
            row["elapsed_seconds"]=round(time.monotonic()-start,3);rows.append(row)
        winner=choose(rows);path=files[winner["candidate"]]
        _,audit=assess(reference,path)
        if sha(source)!=before:raise ValueError("Source changed during reconstruction")
        if overwrite:os.replace(path,output)
        else:os.link(path,output)
        audit["file"]=str(output)
    return {"output":str(output),"engine":ENGINE,"quality":"ranked","width":reference.width,"height":reference.height,
            "audit":audit,"fusion":{"winner":winner["candidate"],"candidates":rows,
            "external_cell_runtime_used":cell_runtime is not None,"semantic_accuracy_verified":False,
            "human_review_required":True,"ranking":"visual-loss-v1 / complexity tie margin 0.001"}}
