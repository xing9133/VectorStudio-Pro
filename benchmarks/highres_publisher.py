"""Discover publisher full-size raster, then test direct native Cell64 at its own dimensions.
Never upscale a web thumbnail. First acquisition is not a previously pinned source.
"""
import argparse,hashlib,io,json,os,time
from pathlib import Path
from urllib.request import Request,urlopen
from PIL import Image
from vectorstudio.cell_engine import LocalCellRuntime,trace_cell
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.fusion import full_resolution_metrics
from vectorstudio._free_svg.validate_vector_svg import audit_svg

def main():
    p=argparse.ArgumentParser();p.add_argument("--sample",required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    manifest=json.loads(Path(__file__).with_name("real_sci_corpus.json").read_text())
    row=next(r for r in manifest if r["id"]==a.sample)
    stem=row["download"].removesuffix("-550.jpg")
    if stem==row["download"] or not stem.startswith("https://mdpi-res.com/"):raise ValueError("Unexpected publisher source")
    out=a.output;out.mkdir();report={"sample":row,"source_pinned_before_run":False,"attempts":[],"status":"source_failed","resized_input":False}
    def save():
        (out/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    chosen=None
    for ext in (".png",".jpg"):
        url=stem+ext;attempt={"url":url}
        try:
            with urlopen(Request(url,headers={"User-Agent":"VectorStudio research benchmark/1.0"}),timeout=60) as response:
                raw=response.read(30_000_001);attempt["resolved_url"]=response.geturl()
            if len(raw)>30_000_000:raise ValueError("Full image exceeds byte limit")
            with Image.open(io.BytesIO(raw)) as im:
                attempt.update(format=im.format,size=list(im.size),sha256=hashlib.sha256(raw).hexdigest())
                if im.format not in ("PNG","JPEG") or getattr(im,"n_frames",1)!=1:raise ValueError("Not a single publisher raster")
                if min(im.size)<100 or max(im.size)<2000 or im.width*im.height>16_000_000:raise ValueError("Outside supported native high-resolution size")
                candidate=(raw,im.size,im.format,attempt)
                if chosen is None or im.width*im.height>chosen[1][0]*chosen[1][1]:chosen=candidate
                attempt["status"]="eligible"
        except Exception as exc:attempt.update(status="rejected",reason=str(exc)[:350])
        report["attempts"].append(attempt);save()
    if chosen is not None:
        raw,size,fmt,attempt=chosen;src=out/("publisher-original"+(".png" if fmt=="PNG" else ".jpg"));src.write_bytes(raw)
        report.update(source_url=attempt["url"],source_sha256=attempt["sha256"],source_size=list(size),status="acquired")
        (out/"SOURCE.txt").write_text(row["credit"]+"\n"+row["article"]+"\n"+row["license"]+"\n"+attempt["url"]+"\nFirst acquisition, not independently pinned before run.\n",encoding="utf-8");save()
        try:
            runtime=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
            svg=out/"cell64.svg";tick=time.perf_counter();trace_cell(src,svg,runtime=runtime,engine="cell-precision-64");report["trace_seconds"]=time.perf_counter()-tick
            d=SVGDocument(svg);im=d.preview()
            from vectorstudio.engine import read_diagram
            ref=read_diagram(src)
            if im.size!=ref.size:raise ValueError("Native source canvas differs")
            facts=audit_svg(svg,strict_ids=True,allow_raster=False)
            report.update(metrics=full_resolution_metrics(ref,im),audit=facts["status"],raster_nodes=facts["raster_node_count"],vector_nodes=facts["vector_element_count"])
            im.save(out/"preview.png")
            report["status"]="measured"
            report["visual_gate"]=facts["status"]=="PASS" and facts["raster_node_count"]==0 and report["metrics"]["full_resolution_rgb_ssim"]>=.97
            report["semantic_completeness_verified"]=False
        except Exception as exc:report.update(status="trace_failed",reason=str(exc)[:500])
    save();print("HIGHRES_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report.get("visual_gate") else 1
if __name__=="__main__":raise SystemExit(main())
