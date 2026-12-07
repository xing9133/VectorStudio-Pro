"""Real-source object editing diagnostics, independent of the unavailable Cell engine.

Existing development contour is NOT a gold-standard semantic annotation.
No human approval is simulated as scientific verification.
"""
import argparse,io,json,hashlib,os
from pathlib import Path
from urllib.request import Request,urlopen
import numpy as np
from PIL import Image,ImageDraw
from vectorstudio.fusion import reconstruct,full_resolution_metrics,sha
from vectorstudio.cell_engine import LocalCellRuntime,trace_cell
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.scientific_objects import propose_contour,apply_contour,export_selection,collect_selection
from vectorstudio.canvas_pick import hits
from vectorstudio.asset_library import Library
from vectorstudio._free_svg.validate_vector_svg import audit_svg

URL="https://mdpi-res.com/pharmaceuticals/pharmaceuticals-14-00416/article_deploy/html/images/pharmaceuticals-14-00416-g002-550.jpg"
CREDIT="Moraes et al. (2021), Pharmaceuticals 14(5), 416, Fig. 2, doi:10.3390/ph14050416; CC BY 4.0; automated derived reconstruction"
POLYGON=[(247,198),(257,194),(275,192),(288,194),(298,198),(303,205),(299,214),(287,220),(270,222),(252,220),(247,216)]
ASSET=b'<svg xmlns="http://www.w3.org/2000/svg" width="60" height="30" viewBox="0 0 60 30"><ellipse cx="30" cy="15" rx="28" ry="13" fill="#dd9966"/><path d="M10 15 Q15 2 20 15 T30 15 T40 15 T50 15" stroke="#884422" stroke-width="2" fill="none"/></svg>'


def delta(a,b):
    if a.size!=b.size:raise ValueError("Image dimensions differ")
    return np.any(np.asarray(a.convert("RGBA"))!=np.asarray(b.convert("RGBA")),axis=2)


def diagnostics(doc,points,out,*,label="Mitochondrion development contour",credit=CREDIT):
    """Execute isolated operations; record each failure, never certify completeness."""
    out=Path(out);out.mkdir(exist_ok=False)
    before=doc.preview();state=xml(doc.root)
    mask=Image.new("1",before.size);ImageDraw.Draw(mask).polygon(points,fill=1)
    mask=np.asarray(mask,dtype=bool)
    report={"candidate_status":"unresolved","operations":{},"semantic_completeness_verified":False,
            "automatic_recognition_verified":False,"human_review_required":True}
    def save(): (out/"object-report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    def run(name,fn):
        try:
            facts=fn()
            report["operations"][name]={"status":"pass",**(facts or {})}
        except Exception as exc:
            report["operations"][name]={"status":"fail","reason":str(exc)[:300]}
        save()
    try:
        p=propose_contour(doc,points,label)
        report["proposal"]=p["report"]
        report["baseline_contour_visible_pixels"]=p["report"].get("baseline_visible_pixels",0)
        report["enhanced_contour_visible_pixels"]=p["report"].get("enhanced_visible_pixels",0)
        report["coverage_change_pixels"]=report["enhanced_contour_visible_pixels"]-report["baseline_contour_visible_pixels"]
        report["candidate_status"]=p["report"]["status"]
        if xml(doc.root)!=state:raise AssertionError("Planning mutated source")
        if p["report"]["status"]!="partial_group":save();return report
        p["isolated"].save(out/"isolated.png");p["removed"].save(out/"removed.png")
        p["coverage_review"].save(out/"coverage-review.png")
        before.save(out/"before.png")
        changed=delta(before,p["removed"])
        report["removed_pixels"]=int(changed.sum())
        report["outside_contour_changed_pixels"]=int((changed&~mask).sum())
        report["uncovered_contour_pixels"]=int((mask&~changed).sum())
        report["contour_visible_change_fraction"]=float((changed&mask).sum()/mask.sum())
        # Test-only confirmation exercises the editor transaction; not an expert review.
        key=apply_contour(doc,p,confirmed=True)
        if delta(before,doc.preview()).any():raise AssertionError("Grouping changed pixels")
        grouped=out/"grouped.svg";doc.export(grouped)
        report["grouping_pixel_exact"]=True
        report["candidate_id"]=key
        report["candidate_status"]="partial_group"
    except Exception as exc:
        report["candidate_status"]="error";report["reason"]=str(exc)[:300];save();return report
    save()

    def fresh():return SVGDocument(grouped)
    def check_undo(d,original):
        if not d.undo() or xml(d.root)!=original:raise AssertionError("Undo mismatch")
    def pick():
        d=fresh();xs,ys=np.where(changed)
        # Try a bounded sample of pixels that actually changed when removed.
        indices=np.linspace(0,len(xs)-1,min(12,len(xs)),dtype=int)
        picked=sum(key in hits(d,float(ys[i])+.5,float(xs[i])+.5,before.size,limit=1) for i in indices)
        if not picked:raise AssertionError("Candidate not frontmost at sampled visible pixels")
        return {"sampled_points":len(indices),"successful_points":picked,"success_fraction":picked/len(indices)}
    def transform():
        d=fresh();original=xml(d.root);d.move_many([key],15,0)
        moved=d.preview();moved.save(out/"moved.png")
        if not delta(before,moved).any():raise AssertionError("Move made no visible change")
        check_undo(d,original)
        b=d.visible_box(key)
        if b is None:raise AssertionError("No visible bounds")
        d.transform_many([key],sx=.8,sy=.8,pivot=((b[0]+b[2])/2,(b[1]+b[3])/2))
        scaled=d.preview();scaled.save(out/"scaled.png")
        if not delta(before,scaled).any():raise AssertionError("Scale made no visible change")
        check_undo(d,original);return {"undo_exact":True}
    def duplicate():
        d=fresh();original=xml(d.root);copied,=d.duplicate_objects([key],20,0)
        d.preview().save(out/"duplicate.png")
        d.delete_objects([copied])
        if delta(before,d.preview()).any():raise AssertionError("Delete duplicate altered original")
        d.undo();d.undo()
        if xml(d.root)!=original:raise AssertionError("Duplicate undo mismatch")
        return {"undo_exact":True}
    def remove():
        d=fresh();original=xml(d.root);d.delete_objects([key])
        pixels=delta(before,d.preview())
        if not pixels.any() or (pixels&~mask).any():raise AssertionError("Deletion outside contour or no effect")
        d.preview().save(out/"deleted.png");check_undo(d,original)
        return {"outside_contour_changed_pixels":int((pixels&~mask).sum()),"undo_exact":True}
    def export():
        d=fresh();target=out/"object.svg";export_selection(d,[key],target)
        audit=audit_svg(target,strict_ids=True,allow_raster=False)
        if audit["status"]!="PASS":raise AssertionError("Invalid standalone SVG")
        isolated=SVGDocument(target);isolated.preview().save(out/"object.png")
        return {"vector_elements":audit["vector_element_count"],"svg_bytes":target.stat().st_size}
    def replace():
        d=fresh();original=xml(d.root)
        proposal=d.preview_asset_replacement(key,ASSET)
        new=d.apply_asset_replacement(proposal)
        if d.nodes[key].get("display")!="none" or new not in d.nodes:raise AssertionError("Replacement not applied")
        d.preview().save(out/"replaced.png");check_undo(d,original)
        return {"undo_exact":True,"replacement_asset":"original synthetic test symbol"}
    def collection():
        d=fresh();lib=Library(out/"local-library")
        kw=dict(provenance=credit,license="CC BY 4.0; verify figure-specific attribution",confirmed=True)
        a=collect_selection(d,[key],lib,label,**kw)
        b=collect_selection(d,[key],lib,label,**kw)
        if a["id"]!=b["id"] or b["new"]:raise AssertionError("Deduplication failed")
        # Reinsert actual saved SVG on a blank native document.
        target=SVGDocument.blank(200,160)
        target.add_asset(lib.get(a["id"]),(20,20,180,140),sources=lib.sources(a["id"]))
        target.export(out/"reinserted.svg");target.preview().save(out/"reinserted.png")
        return {"deduplicated":True,"source_records":a["sources"]}
    for name,fn in (("canvas_pick",pick),("move_scale",transform),("duplicate_delete",duplicate),("delete",remove),("export_svg",export),("replace_svg",replace),("collect_reinsert",collection)):
        run(name,fn)
    report["operations_passed"]=sum(r["status"]=="pass" for r in report["operations"].values())
    report["operations_total"]=7
    report["all_operations_passed"]=report["operations_passed"]==7
    save();return report


def batch_diagnostics(doc,regions,out):
    from vectorstudio.scientific_objects import propose_batch,apply_batch
    from vectorstudio.semantic_regions import reviewed
    out=Path(out);out.mkdir()
    result={"status":"incomplete","rows":[],"all_objects_passed":False}
    try:
        original=xml(doc.root);before=doc.preview()
        proposal=propose_batch(doc,regions)
        result["rows"]=proposal["rows"]
        keys=apply_batch(doc,proposal,confirmed=True)
        if delta(before,doc.preview()).any():raise AssertionError("Batch changed source pixels")
        grouped=out/"all-objects.svg";doc.export(grouped);doc.preview().save(out/"all-objects.png")
        records=[];baseline=xml(doc.root)
        for row,(_,mask,_) in zip(proposal["rows"],reviewed(regions,before.size)):
            if row["status"]!="partial_group":continue
            key=row["group_id"]
            others={k:xml(doc.nodes[k]) for k in keys if k!=key}
            doc.delete_objects([key])
            changed=delta(before,doc.preview())
            if not changed.any() or (changed&~mask).any():raise AssertionError("Batch delete affects unrelated pixels")
            if any(xml(doc.nodes[k])!=v for k,v in others.items()):raise AssertionError("Other object geometry changed")
            doc.preview().save(out/(row["id"]+"-removed.png"))
            if not doc.undo() or xml(doc.root)!=baseline:raise AssertionError("Batch undo mismatch")
            records.append({"id":row["id"],"outside_changed_pixels":0,"other_objects_preserved":True})
        result["deletion_checks"]=records
        result["all_objects_passed"]=len(records)==len(regions)
        result["status"]="pass" if result["all_objects_passed"] else "incomplete"
        if not doc.undo() or xml(doc.root)!=original:raise AssertionError("Batch transaction undo failed")
    except Exception as exc:
        result["status"]="incomplete";result["all_objects_passed"]=False;result["reason"]=str(exc)[:300]
    (out/"batch-report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=Path("real-object-results"))
    parser.add_argument("--reference",type=Path,help="Optional exact licensed 550x332 source, supplied locally")
    parser.add_argument("--svg",type=Path,help="Optional already reconstructed registered SVG; engine recorded as supplied")
    parser.add_argument("--engine",choices=("embedded","cell-precision-64"),default="embedded")
    parser.add_argument("--multi-object",action="store_true",help="Run visually annotated development contours independently")
    a=parser.parse_args(argv)
    if a.svg and a.engine!="embedded":parser.error("Supplied SVG has unverified engine provenance")
    out=a.output;out.mkdir(exist_ok=False)
    report={"source":URL,"credit":CREDIT,"engine":"supplied SVG" if a.svg else ("Cell Precision 64" if a.engine=="cell-precision-64" else "embedded Free-Svg only"),
            "cell_precision_tested":False,"semantic_completeness_verified":False,"status":"started"}
    def save(): (out/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    save()
    try:
        if a.reference:
            raw=a.reference.read_bytes()
        else:
            with urlopen(Request(URL,headers={"User-Agent":"VectorStudio research benchmark/1.0"}),timeout=45) as response:
                raw=response.read(20_000_001)
        if len(raw)>20_000_000:raise ValueError("Source exceeds limit")
        report["source_sha256"]=hashlib.sha256(raw).hexdigest()
        if not a.reference and report["source_sha256"]!="cdb3070ba5b1bbda35210bf7abd6dc4ef67426e61c7286708985cf8ee76138b5":
            raise ValueError("Published source changed from previous real-object benchmark")
        with Image.open(io.BytesIO(raw)) as im:
            if im.size!=(550,332):raise ValueError("Source dimensions differ from the existing development contour")
            ref=im.convert("RGBA")
        src=out/"original.png";ref.save(src)
        outline=ref.copy();ImageDraw.Draw(outline).line(POLYGON+[POLYGON[0]],fill="#ff8800",width=2)
        outline.save(out/"reference-contour.png")
        target=out/"baseline.svg"
        if a.svg:
            target.write_bytes(a.svg.read_bytes())
        elif a.engine=="cell-precision-64":
            runtime=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
            report["reconstruction"]=trace_cell(src,target,runtime=runtime,engine="cell-precision-64")
            report["cell_precision_tested"]=True
            report["recovered_source_snapshot"]=runtime.recovered
        else:
            report["reconstruction"]=reconstruct(src,target,cell_runtime=None)["fusion"]
        d=SVGDocument(target);preview=d.preview()
        if preview.size!=ref.size:raise ValueError("Unregistered SVG")
        preview.save(out/"baseline.png")
        report["baseline_metrics"]=full_resolution_metrics(ref,preview)
        report["baseline_svg_sha256"]=sha(target);save()
        if a.multi_object:
            manifest=json.loads(Path(__file__).with_name("real_object_regions.json").read_text(encoding="utf-8"))
            if report["source_sha256"]!=manifest["source_sha256"] or list(ref.size)!=manifest["canvas"]:
                raise ValueError("Multi-object annotations require the exact pinned publisher bytes")
            from vectorstudio.semantic_regions import reviewed
            reviewed(manifest["regions"],ref.size)
            report["annotation_status"]=manifest["annotation_status"]
            report["objects"]={}
            overlay=ref.copy();draw=ImageDraw.Draw(overlay)
            for i,row in enumerate(manifest["regions"],1):
                points=[tuple(p) for p in row["polygon"]]
                draw.line(points+[points[0]],fill="#ff8800",width=2)
                draw.text(points[0],str(i),fill="#bb3300")
                result=diagnostics(SVGDocument(target),points,out/row["id"],label=row["label"])
                report["objects"][row["id"]]=result
                overlay.save(out/"multi-object-contours.png");save()
            report["simultaneous_batch"]=batch_diagnostics(SVGDocument(target),manifest["regions"],out/"simultaneous")
            save()
            results=list(report["objects"].values())
            report["objects_tested"]=len(results)
            report["objects_with_candidate"]=sum(r["candidate_status"]=="partial_group" for r in results)
            report["objects_all_operations_passed"]=sum(bool(r.get("all_operations_passed")) for r in results)
            report["status"]="candidate_operations_passed" if all(r.get("all_operations_passed") for r in results) and report["simultaneous_batch"].get("all_objects_passed") else "incomplete"
        else:
            result=diagnostics(d,POLYGON,out/"object")
            report["object"]=result
            report["status"]="candidate_operations_passed" if result.get("all_operations_passed") else "incomplete"
    except Exception as exc:
        report["status"]="blocked_or_failed";report["reason"]=str(exc)[:500]
    save()
    print(json.dumps(report,ensure_ascii=False))
    # The benchmark's exit code does not confuse candidate operation success with semantic accuracy.
    return 0 if report["status"]=="candidate_operations_passed" else 1

if __name__=="__main__":raise SystemExit(main())
