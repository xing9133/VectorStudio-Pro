"""Official SAM box-only segmentation followed by native local tracing.

The highest model-score candidate is selected for a reproducible engineering
test, not approved for publication. Reference contours are rough prompts.
"""
import argparse,json,os,time
from pathlib import Path
import numpy as np
from PIL import Image
from vectorstudio.fusion import sha
from vectorstudio.cell_engine import LocalCellRuntime
from vectorstudio.semantic_masks import CONFIGS,load_predictor
from vectorstudio.semantic_regions import reviewed
from vectorstudio.region_mask import predict_box,overlay
from vectorstudio.region_first import trace_region,save_result
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.scientific_objects import export_selection
from benchmarks.corpus_sam import PIN

def main():
    p=argparse.ArgumentParser();p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--checkpoint",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    out=a.output;out.mkdir();here=Path(__file__).parent
    sample=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
    report={"sample":sample,"actual_model_inference":False,"semantic_completeness_verified":False,"selection":"highest score for automated test only","objects":[]}
    def save():
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    try:
        raw=a.input/"publisher-image.bin"
        if sha(raw)!=sample["sha256"] or sha(a.checkpoint)!=PIN:raise ValueError("Source or checkpoint changed")
        with Image.open(raw) as im:source=im.convert("RGBA")
        if list(source.size)!=sample["dimensions"]:raise ValueError("Source size changed")
        import torch
        torch.set_num_threads(2);torch.set_num_interop_threads(1)
        predictor=load_predictor(a.checkpoint,CONFIGS[0],"cpu")
        runtime=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
        for r,hint,box in reviewed(ann["regions"],source.size):
            x,y,X,Y=box;box=(max(0,x-3),max(0,y-3),min(source.width,X+3),min(source.height,Y+3));x,y,X,Y=box
            case=out/r["id"];case.mkdir();row={"id":r["id"],"box":list(box)}
            try:
                start=time.perf_counter()
                with torch.inference_mode():candidates=predict_box(source,box,predictor)
                row["sam_seconds"]=time.perf_counter()-start
                report["actual_model_inference"]=True
                row["candidates"]=[]
                h=hint[y:Y,x:X]
                for i,c in enumerate(candidates):
                    m=c["mask"];overlay(source.crop(box),m).save(case/f"candidate-{i+1}.png")
                    Image.fromarray(m.astype(np.uint8)*255).save(case/f"mask-{i+1}.png")
                    row["candidates"].append({**{k:v for k,v in c.items() if k!="mask"},"rough_contour_iou":float((m&h).sum()/(m|h).sum())})
                m=candidates[0]["mask"];result=trace_region(source,box,runtime=runtime,mask=m)
                result["reference"].save(case/"reference.png");result["preview"].save(case/"preview.png")
                path=save_result(result,case/"object.svg",confirmed=True)
                d=SVGDocument(path);state=xml(d.root);key=result["report"]["group_id"]
                d.move_many([key],3,0)
                if not d.undo() or xml(d.root)!=state:raise ValueError("Move undo failed")
                export_selection(d,[key],case/"standalone.svg")
                row.update(result["report"],status="pass",move_undo=True,standalone_export=True)
            except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
            report["objects"].append(row);save()
        report["status"]="pass" if all(r["status"]=="pass" for r in report["objects"]) and len(report["objects"])==len(ann["regions"]) else "incomplete"
    except Exception as exc:report.update(status="failed",reason=str(exc)[:500])
    save();print("REGION_FIRST_SAM_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report["status"]=="pass" else 1
if __name__=="__main__":raise SystemExit(main())
