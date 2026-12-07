"""New-image object edit diagnostics from immutable first-run corpus artifacts."""
import argparse,json,io
from pathlib import Path
from PIL import Image,ImageDraw
from vectorstudio.fusion import sha
from vectorstudio.svg_document import SVGDocument
from vectorstudio.semantic_regions import reviewed
from benchmarks.real_objects import diagnostics,batch_diagnostics

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    folder=Path(__file__).parent
    row=next(x for x in json.loads((folder/"real_sci_corpus.json").read_text(encoding="utf-8")) if x["id"]==a.sample)
    annotation=next(x for x in json.loads((folder/"corpus_object_regions.json").read_text(encoding="utf-8")) if x["id"]==a.sample)
    out=a.output;out.mkdir()
    report={"sample":row,"artifact_run_id":47832283093,"annotation_status":"New visual development contours, not independent expert ground truth; nearby paths may overlap","objects":{},"semantic_completeness_verified":False}
    def save():
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    try:
        raw=a.input/"publisher-image.bin";svg=a.input/"cell64.svg"
        if sha(raw)!=row["sha256"] or sha(svg)!=annotation["svg_sha256"]:raise ValueError("Exact original or trace digest mismatch")
        with Image.open(raw) as im:ref=im.convert("RGBA")
        doc=SVGDocument(svg)
        if list(ref.size)!=row["dimensions"] or doc.preview().size!=ref.size:raise ValueError("Canvas mismatch")
        regions=annotation["regions"];reviewed(regions,ref.size)
        ref.save(out/"original.png")
        overlay=ref.copy();draw=ImageDraw.Draw(overlay)
        for r in regions:
            pts=[tuple(p) for p in r["polygon"]]
            draw.line(pts+[pts[0]],fill="#ff8800",width=2);draw.text(pts[0],r["id"],fill="#bb3300")
        overlay.save(out/"review-contours.png")
        for r in regions:
            try:report["objects"][r["id"]]=diagnostics(SVGDocument(svg),[tuple(p) for p in r["polygon"]],out/r["id"],label=r["label"],credit=row["credit"]+"; "+row["article"])
            except Exception as exc:report["objects"][r["id"]]={"candidate_status":"error","reason":str(exc)[:500]}
            save()
        report["simultaneous"]=batch_diagnostics(SVGDocument(svg),regions,out/"simultaneous")
        report["objects_tested"]=len(regions)
        report["objects_passed"]=sum(bool(x.get("all_operations_passed")) for x in report["objects"].values())
        report["status"]="pass" if report["objects_passed"]==len(regions) and report["simultaneous"]["all_objects_passed"] else "incomplete"
    except Exception as exc:report.update(status="blocked_or_failed",reason=str(exc)[:500])
    save();print("CORPUS_OBJECT_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report["status"]=="pass" else 1
if __name__=="__main__":raise SystemExit(main())
