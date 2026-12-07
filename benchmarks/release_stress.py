"""P6 stress with real archived SVG geometry at native and enlarged viewport.
No claim of high-resolution source tracing or actual desktop mouse timing.
"""
import argparse,gc,hashlib,json,resource,statistics,time
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml,tag,RENDER_CACHE_BUDGET
from vectorstudio.project_file import save_project,load_project
from vectorstudio._free_svg.validate_vector_svg import audit_svg
from vectorstudio.fusion import sha

def rss():
    # This workflow runs on Linux. ru_maxrss is peak process KiB, not live RSS.
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2)

def pixel_hash(im):return hashlib.sha256(im.tobytes()).hexdigest()

def exercise(svg,source,out,scale,cycles):
    root=ET.parse(svg).getroot()
    w,h=source.size;size=(w*scale,h*scale)
    root.set("width",str(size[0]));root.set("height",str(size[1]))
    p=out/f"viewport-{scale}.svg";p.write_bytes(xml(root))
    d=SVGDocument(p)
    start=xml(d.root);initial=pixel_hash(d.preview())
    key=next(k for k,n in d.nodes.items() if tag(n)=="path" and d.parents[n] is d.root and not d.is_locked(k))
    elapsed=[];peak_before=rss()
    # Each cycle executes a real edit, preview, undo, redo, undo; no no-op edits.
    for i in range(cycles):
        tick=time.perf_counter()
        d.move_many([key],1+(i%3),0)
        edited=xml(d.root);changed=pixel_hash(d.preview())
        if edited==start:raise ValueError("No edit")
        if not d.undo() or xml(d.root)!=start or pixel_hash(d.preview())!=initial:raise ValueError("Undo differs")
        if not d.redo() or xml(d.root)!=edited or pixel_hash(d.preview())!=changed:raise ValueError("Redo differs")
        if not d.undo() or xml(d.root)!=start:raise ValueError("Final undo differs")
        elapsed.append((time.perf_counter()-tick)*1000)
    # Exercise bounded history separately, without retaining unbounded snapshots.
    for i in range(35 if scale==1 else 6):d.move_many([key],1,0)
    if len(d.history)>30 or d._history_bytes>96*1024*1024:raise ValueError("Undo history exceeds budget")
    if d.render_cache_bytes()>RENDER_CACHE_BUDGET:raise ValueError("Preview cache exceeds budget")
    final=out/f"edited-{scale}.svg";d.export(final);facts=audit_svg(final,strict_ids=True,allow_raster=False)
    if facts["status"]!="PASS" or facts["raster_node_count"]:raise ValueError("SVG audit failed")
    # Original registered reference remains native source pixels, even for the enlarged render viewport.
    project=out/f"stress-{scale}.vsproj";save_project(project,source,d)
    ref,reloaded=load_project(project)
    if pixel_hash(ref)!=pixel_hash(source) or pixel_hash(reloaded.preview())!=pixel_hash(d.preview()):raise ValueError("Project roundtrip differs")
    row={"viewport":list(size),"scale":scale,"cycles":cycles,"edit_undo_redo_undo_operations":cycles*4,
         "median_cycle_ms":statistics.median(elapsed),"max_cycle_ms":max(elapsed),"peak_rss_mib_before":peak_before,"peak_rss_mib_after":rss(),
         "history_entries":len(d.history),"history_bytes":d._history_bytes,"render_cache_bytes":d.render_cache_bytes(),"raster_nodes":facts["raster_node_count"],"project_roundtrip":True,"native_audit":True}
    del d,reloaded,ref;gc.collect()
    return row

def main():
    p=argparse.ArgumentParser();p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    here=Path(__file__).parent
    row=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
    raw=a.input/"publisher-image.bin";svg=a.input/"cell64.svg"
    if sha(raw)!=row["sha256"] or sha(svg)!=ann["svg_sha256"]:raise ValueError("Pinned inputs changed")
    with Image.open(raw) as im:source=im.convert("RGBA")
    out=a.output;out.mkdir();report={"sample":a.sample,"source_size":list(source.size),"enlarged_viewport_not_native_highres_source":True,"phases":[]}
    for scale,cycles in ((1,40),(6,8)):
        report["phases"].append(exercise(svg,source,out,scale,cycles))
        (out/"report.json").write_text(json.dumps(report,indent=2))
    report["source_unchanged"]=sha(raw)==row["sha256"] and sha(svg)==ann["svg_sha256"]
    if not report["source_unchanged"]:raise ValueError("Source changed")
    (out/"report.json").write_text(json.dumps(report,indent=2));print("RELEASE_STRESS_RESULT",json.dumps(report),flush=True)
if __name__=="__main__":main()
