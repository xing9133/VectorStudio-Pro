"""V3.5.50: first multi-publication visual/native edit/OCR diagnostic batch.
New images are not expert-annotated. No automatic recognition accuracy claim.
Failures stay in the denominator; no synthetic replacement or cherry picking.
"""
import argparse,hashlib,io,json,os,time
from pathlib import Path
from urllib.request import Request,urlopen
from PIL import Image
from vectorstudio.cell_engine import LocalCellRuntime,trace_cell
from vectorstudio.svg_document import SVGDocument,xml,tag
from vectorstudio.fusion import full_resolution_metrics,reconstruct,heatmap
from vectorstudio._free_svg.validate_vector_svg import audit_svg
from vectorstudio.text_table import recovery_audit,native_rows,replace_text
from vectorstudio import ocr

MANIFEST=Path(__file__).with_name("real_sci_corpus.json")
def sha_bytes(b):return hashlib.sha256(b).hexdigest()

def source(row,out,local=None):
    if local is not None:
        with Path(local).open("rb") as stream:raw=stream.read(20_000_001)
    else:
        with urlopen(Request(row["download"],headers={"User-Agent":"VectorStudio research benchmark/1.0"}),timeout=50) as response:
            raw=response.read(20_000_001)
    digest=sha_bytes(raw)
    if len(raw)>20_000_000:raise ValueError("Source exceeds size limit")
    if row["sha256"] and digest!=row["sha256"]:raise ValueError(f"Pinned digest mismatch: expected {row['sha256']}; received {digest}; no substitution")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ("JPEG","PNG") or min(im.size)<100 or im.width*im.height>16_000_000:raise ValueError("Unexpected source raster")
        if row.get("dimensions") is not None and list(im.size)!=row["dimensions"]:raise ValueError("Pinned source canvas mismatch")
        ref=im.convert("RGBA")
    (out/"publisher-image.bin").write_bytes(raw);ref.save(out/"original.png")
    (out/"SOURCE.txt").write_text(row["credit"]+"\n"+row["article"]+"\n"+row["license"]+"\n"+row["download"]+"\nAutomated derived diagnostic, not original artwork.\n",encoding="utf-8")
    return ref,digest

def measure(ref,path,out,name):
    audit=audit_svg(path,strict_ids=True,allow_raster=False)
    d=SVGDocument(path);im=d.preview()
    if im.size!=ref.size:raise ValueError("Canvas mismatch")
    facts=full_resolution_metrics(ref,im)
    im.save(out/(name+".png"));heatmap(ref,im).save(out/(name+"-heat.png"))
    return {"metrics":facts,"audit_status":audit["status"],"vector_nodes":audit["vector_element_count"],
            "raster_nodes":audit["raster_node_count"],"native_text":len(native_rows(d)),"svg_bytes":path.stat().st_size,
            "visual_gate":facts["full_resolution_rgb_ssim"]>=.97 and audit["status"]=="PASS" and audit["raster_node_count"]==0}

def geometry_probe(path):
    d=SVGDocument(path);state=xml(d.root);before=d.preview().tobytes()
    # Primitive edit only, not a verified complete biological object.
    candidates=[n.get("id") for n in d.root if tag(n) in ("path","rect","ellipse","circle","polygon") and n.get("id")]
    attempts=[]
    for key in candidates[:20]:
        try:
            d=SVGDocument(path);d.transform(key,dx=2,dy=2)
            if d.preview().tobytes()==before:continue
            if not d.undo() or xml(d.root)!=state:raise AssertionError("Undo mismatch")
            return {"status":"pass","id":key,"scope":"one visible root primitive, not complete object","undo_exact":True}
        except Exception as exc:attempts.append(str(exc)[:150])
    return {"status":"unresolved","scope":"primitive only","reason":"no tested visible editable primitive","errors":attempts}

def run_case(row,out,runtime,ocr_runtime,with_ocr,local=None):
    out.mkdir();r={"sample":row,"status":"started","modes":{},"object_semantic_accuracy_verified":False,"source_text_total_known":False}
    def save():
        (out/"report.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
    try:
        ref,digest=source(row,out,local);r.update(source_sha256=digest,size=list(ref.size),source_pinned_before_run=bool(row["sha256"]));save()
    except Exception as exc:r.update(status="source_failed",reason=str(exc)[:500]);save();return r
    src=out/"original.png"
    def mode(name,fn):
        started=time.perf_counter();p=out/(name+".svg")
        try:
            extra=fn(p);facts=measure(ref,p,out,name)
            r["modes"][name]={"status":"measured",**facts,"extra":extra,"seconds":time.perf_counter()-started}
        except Exception as exc:r["modes"][name]={"status":"failed","reason":str(exc)[:500],"seconds":time.perf_counter()-started}
        save()
    mode("cell64",lambda p:trace_cell(src,p,runtime=runtime,engine="cell-precision-64"))
    mode("embedded",lambda p:reconstruct(src,p,cell_runtime=None)["fusion"])
    if r["modes"]["cell64"]["status"]=="measured":
        r["primitive_edit"]=geometry_probe(out/"cell64.svg");save()
    if with_ocr:
        def recover(p):
            if ocr_runtime is None:raise RuntimeError("OCR runtime unavailable")
            review=out/"ocr-detected.json";ocr.detect(src,review,ocr_runtime);doc=ocr._json(review)
            for row in doc["text_elements"]:row["approved"]=True
            approved=out/"ocr-raw-test-only.json";ocr._write_json(approved,doc)
            stats=ocr.apply(src,approved,p,ocr_runtime,engine="cell-precision-64",cell_runtime=runtime,fit_typography=True,protect_outside=True)
            d=SVGDocument(p);audit=recovery_audit(d,doc["text_elements"]);stats["native_text_audit"]=audit
            stats["raw_ocr_test_only"]=True
            stats["source_accuracy_verified"]=False
            rows=[x for x in native_rows(d) if x["editable"] and not x["hidden"] and x["text"]]
            if rows:
                state=xml(d.root);row=rows[0]
                geom={k:xml(n) for k,n in d.nodes.items() if tag(n) not in ("text","g")}
                ok=replace_text(d,[row["id"]],row["text"],"VectorStudio edit test")==1
                preserved=all(xml(d.nodes[k])==v for k,v in geom.items())
                undo=d.undo() and xml(d.root)==state
                stats["native_edit_roundtrip"]={"passed":bool(ok and preserved and undo),"geometry_preserved":preserved,"undo_exact":bool(undo)}
            else:stats["native_edit_roundtrip"]={"passed":False,"reason":"no native editable text"}
            return stats
        mode("cell64-ocr",recover)
    r["status"]="measured" if r["modes"]["cell64"]["status"]=="measured" else "trace_failed"
    # New-source semantic extraction requires separately reviewed annotations.
    r["semantic_objects"]={"status":"not_annotated","reason":"No independent annotated mask/object labels for this batch"} 
    save();return r

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True);p.add_argument("--sample",required=True);p.add_argument("--manifest",type=Path,default=MANIFEST);p.add_argument("--ocr",action="store_true");p.add_argument("--local-source",type=Path,help="Exact pinned original publisher bytes");a=p.parse_args(argv)
    samples=json.loads(a.manifest.read_text(encoding="utf-8"));row=next(x for x in samples if x["id"]==a.sample)
    runtime=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
    rt=None
    if a.ocr:
        try:
            home=Path(os.environ["FREE_SVG_HOME"]);rt=ocr.LocalRuntime(os.environ["VECTORSTUDIO_FREE_CHECKOUT"],home,home/"venvs/free-svg/bin/python")
        except Exception as exc:print("OCR_SETUP_FAILED",str(exc)[:500],flush=True)
    r=run_case(row,a.output,runtime,rt,a.ocr,a.local_source)
    print("REAL_CORPUS_RESULT",json.dumps(r,ensure_ascii=False),flush=True)
    return 0 if r["status"]=="measured" and r["modes"]["cell64"]["visual_gate"] and r.get("primitive_edit",{}).get("status")=="pass" and (not a.ocr or r["modes"]["cell64-ocr"]["status"]=="measured" and r["modes"]["cell64-ocr"]["extra"]["native_edit_roundtrip"]["passed"]) else 1
if __name__=="__main__":raise SystemExit(main())
