"""Official SAM 2.1 CPU evaluation on pinned published illustration.
Manual development prompts, not automatic semantic detection or gold truth.
"""
import argparse,hashlib,io,json,os,time
from pathlib import Path
from urllib.request import Request,urlopen
import numpy as np
from PIL import Image
from vectorstudio.cell_engine import LocalCellRuntime,trace_cell
from vectorstudio.semantic_masks import CONFIGS,load_predictor,refine,save_masks,apply_masks,review_masks
from vectorstudio.semantic_regions import reviewed
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.fusion import sha,full_resolution_metrics
from benchmarks.real_objects import URL,CREDIT

def main():
    p=argparse.ArgumentParser();p.add_argument("--checkpoint",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    out=a.output;out.mkdir()
    manifest=json.loads(Path(__file__).with_name("real_object_regions.json").read_text(encoding="utf-8"))
    with urlopen(Request(URL,headers={"User-Agent":"VectorStudio research benchmark/1.0"}),timeout=60) as r:raw=r.read(20_000_001)
    if len(raw)>20_000_000 or hashlib.sha256(raw).hexdigest()!=manifest["source_sha256"]:raise ValueError("Pinned source differs")
    ref=out/"original.png";Image.open(io.BytesIO(raw)).convert("RGBA").save(ref)
    svg=out/"baseline.svg"
    runtime=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
    trace_cell(ref,svg,runtime=runtime,engine="cell-precision-64")
    original=SVGDocument(svg);state=xml(original.root)
    proposal={"version":1,"reference_sha256":sha(ref),"source_sha256":sha(svg),"canvas":manifest["canvas"],"regions":manifest["regions"],"unresolved":[],"review_required":True}
    (out/"proposal.json").write_text(json.dumps(proposal,indent=2),encoding="utf-8")
    import torch
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    start=time.perf_counter();digest=sha(a.checkpoint)
    predictor=load_predictor(a.checkpoint,CONFIGS[0],"cpu")
    try:
        with torch.inference_mode():
            binding,entries,im=refine(ref,svg,proposal,predictor,confirmed=True)
    except Exception as exc:
        (out/"inference-error.json").write_text(json.dumps({"model_loaded":True,"inference_completed":False,"error_type":type(exc).__name__,"error":str(exc)[:600],"checkpoint_sha256":digest,"torch":torch.__version__},indent=2),encoding="utf-8")
        raise
    elapsed=time.perf_counter()-start
    if sha(a.checkpoint)!=digest:raise ValueError("Checkpoint changed")
    manifest_out=save_masks(out/"masks",binding,entries,im,provenance={"provider":"official_local_sam2","config":CONFIGS[0],"checkpoint_sha256":digest,"device":"cpu","upstream_commit":"2b90b9f5ceec907a1c18123530e92e794ad901a4","torch":torch.__version__})
    report={"credit":CREDIT,"actual_model_inference":True,"prompt_source":"manual development polygons; no AI recognition measured","semantic_completeness_verified":False,"elapsed_cpu_seconds_including_load":elapsed,"mask_count":sum(m is not None for _,m,_ in entries),"total_prompts":len(entries),"mask_rows":manifest_out["regions"],"group_rows":[]}
    def save():
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print("REAL_SAM_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    save()
    if not report["mask_count"]:raise AssertionError("Official model returned no bounded mask candidates")
    path=out/"masks/masks.json"
    review_masks(ref,svg,path)
    result=apply_masks(ref,svg,path,out/"grouped",confirmed=True)
    final=SVGDocument(out/"grouped/grouped.svg")
    if original.preview().tobytes()!=final.preview().tobytes():raise AssertionError("Grouping changed source render")
    report["group_rows"]=result["regions"];report["groups"]=sum(r["status"]=="partial_group" for r in result["regions"])
    report["same_mask_deep_scan"]=[{"id":r["id"],"mask_pixels":r.get("region_pixels"),"local_160_visible_pixels":r.get("local_160_visible_pixels"),"selected_visible_pixels":r.get("visible_pixels"),"deep_scan_attempted":r.get("deep_scan_attempted"),"deep_scan_visible_pixels":r.get("deep_scan_visible_pixels"),"deep_scan_footprint_tests":r.get("deep_scan_footprint_tests")} for r in result["regions"]]
    from vectorstudio.scientific_objects import export_selection
    from vectorstudio.canvas_pick import hits
    from copy import deepcopy
    records=[]
    for row in result["regions"]:
        if row["status"]!="partial_group":continue
        key=row["group_id"];baseline=xml(final.root);before=final.preview()
        record={"id":row["id"],"outside_changed_pixels":row["final_outside_changed_pixels"]}
        try:
            export_selection(final,[key],out/(row["id"]+".svg"))
            final.delete_objects([key]);delta=np.any(np.asarray(before)!=np.asarray(final.preview()),axis=2)
            yy,xx=np.where(delta);idx=np.linspace(0,len(xx)-1,min(12,len(xx)),dtype=int)
            if not final.undo() or xml(final.root)!=baseline:raise AssertionError("Undo mismatch")
            record["click_hits"]=sum(key in hits(final,float(xx[i])+.5,float(yy[i])+.5,before.size,limit=1) for i in idx)
            record["click_samples"]=len(idx);record["export_delete_undo_passed"]=True
        except Exception as exc:
            record["export_delete_undo_passed"]=False;record["reason"]=str(exc)[:300]
        records.append(record)
    report["operations"]=records;report["source_svg_unchanged"]=xml(SVGDocument(svg).root)==state
    save()
    if report["groups"]!=report["total_prompts"] or len(records)!=report["groups"] or not all(r["export_delete_undo_passed"] and r.get("click_hits",0)==r.get("click_samples",-1) and r.get("click_samples",0)>0 for r in records):raise AssertionError("Not all prompted objects passed grouping and operation checks")
if __name__=="__main__":main()
