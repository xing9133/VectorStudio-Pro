"""R4 exact-position replacement of real archived local vector crops.

Explicit old candidates are built from the same development polygons. This
checks registration and local editing, not biological object completeness.
"""
import argparse,json
from pathlib import Path
from PIL import Image
import numpy as np
from vectorstudio.fusion import sha
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.scientific_objects import propose_contour,apply_contour,export_selection
from vectorstudio.region_replace import propose,apply
from vectorstudio._free_svg.validate_vector_svg import audit_svg

def main():
    p=argparse.ArgumentParser();p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--local",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    here=Path(__file__).parent
    sample=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
    if sha(a.input/"publisher-image.bin")!=sample["sha256"] or sha(a.input/"cell64.svg")!=ann["svg_sha256"]:raise ValueError("Pinned source changed")
    with Image.open(a.input/"publisher-image.bin") as im:source=im.convert("RGBA")
    local_report=json.loads((a.local/"report.json").read_text())
    rows={r["id"]:r for r in local_report["objects"]}
    out=a.output;out.mkdir();report={"sample":sample,"semantic_completeness_verified":False,"source_run":47841234423,"objects":[]}
    def save():
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    for r in ann["regions"]:
        k=r["id"];case=out/k;case.mkdir();row={"id":k}
        try:
            d=SVGDocument(a.input/"cell64.svg")
            old=propose_contour(d,[tuple(p) for p in r["polygon"]],r["label"],region_id=k)
            key=apply_contour(d,old,confirmed=True);state=xml(d.root)
            folder=a.local/k
            with Image.open(folder/"reference.png") as im:ref=im.convert("RGBA")
            with Image.open(folder/"preview.png") as im:preview=im.convert("RGBA")
            result={"reference":ref,"preview":preview,"svg":(folder/"object.svg").read_bytes(),"report":rows[k]}
            q=propose(d,source,[key],result)
            for name in ("before","cleared","after"):q[name].save(case/(name+".png"))
            new=apply(d,q,confirmed=True);replacement_state=xml(d.root);d.export(case/"replaced.svg")
            if audit_svg(case/"replaced.svg",strict_ids=True,allow_raster=False)["status"]!="PASS":raise ValueError("Native audit failed")
            export_selection(d,[new],case/"object.svg")
            d.move_many([new],10,0);d.preview().save(case/"moved.png")
            if not d.undo() or xml(d.root)!=replacement_state:raise ValueError("Move undo mismatch")
            if not d.undo() or xml(d.root)!=state:raise ValueError("Replacement undo mismatch")
            row.update(status="pass",outside_changed_pixels=q["outside_changed_pixels"],cleared_pixels=q["cleared_pixels"],changed_pixels=q["changed_pixels"],reviewed_mask_pixels=int((np.asarray(ref)[:,:,3]>0).sum()),move_undo=True,replacement_undo=True,standalone_export=True)
        except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
        report["objects"].append(row);save()
    report["status"]="pass" if all(r["status"]=="pass" for r in report["objects"]) else "incomplete";save()
    print("REGION_REPLACE_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report["status"]=="pass" else 1
if __name__=="__main__":raise SystemExit(main())
