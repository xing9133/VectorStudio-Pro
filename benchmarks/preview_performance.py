"""Same-document preview benchmark on pinned actual Cell64 corpus artifacts.

Uncached mode explicitly evicts the frame before each preview. This
isolates preview caching, not end-to-end Cell64 tracing or mouse latency.
"""
import argparse,json,time,statistics
from pathlib import Path
from unittest.mock import patch
from vectorstudio.svg_document import SVGDocument,render,xml
from vectorstudio.fusion import sha

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--sample",required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    here=Path(__file__).parent
    row=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    raw=a.input/"publisher-image.bin";svg=a.input/"cell64.svg"
    if sha(raw)!=row["sha256"]:raise ValueError("Pinned publisher source changed")
    if a.sample in ("stroke-autophagy","ipf-fibroblast","sepsis-aki"):
        ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
        if sha(svg)!=ann["svg_sha256"]:raise ValueError("Pinned SVG changed")
    d=SVGDocument(svg);state=xml(d.root);expected=d.preview().tobytes()
    results={}
    for mode in ("uncached","cached"):
        times=[]
        with patch("vectorstudio.svg_document.render",wraps=render) as spy:
            for _ in range(25):
                if mode=="uncached":d._render_cache=None
                start=time.perf_counter();im=d.preview();times.append((time.perf_counter()-start)*1000)
                if im.tobytes()!=expected:raise ValueError("Preview pixel mismatch")
            results[mode]={"renders":spy.call_count,"median_ms":statistics.median(times),"total_ms":sum(times),"samples":len(times)}
    if results["uncached"]["renders"]!=25 or results["cached"]["renders"]!=0:raise ValueError("Unexpected render count")
    if xml(d.root)!=state:raise ValueError("SVG mutated by preview")
    report={"sample":a.sample,"canvas":list(d.preview().size),"nodes":len(d.nodes),"svg_bytes":svg.stat().st_size,"svg_sha256":sha(svg),"source_sha256":sha(raw),"pixel_exact":True,"xml_unchanged":True,**results}
    report["median_speed_ratio"]=results["uncached"]["median_ms"]/max(results["cached"]["median_ms"],1e-9)
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("PREVIEW_PERF_RESULT",json.dumps(report),flush=True)
if __name__=="__main__":main()
