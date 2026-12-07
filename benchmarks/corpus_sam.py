"""Official SAM2.1 on three new published figures, exact archived Cell64 traces.

Manual prompts, not independent semantic ground truth. Compare deletion
footprints inside the SAME rough development polygon as the earlier run.
"""
import argparse,json,time
from pathlib import Path
import numpy as np
from PIL import Image
from vectorstudio.fusion import sha
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.semantic_regions import reviewed
from vectorstudio.semantic_masks import CONFIGS,load_predictor,refine,save_masks,apply_masks,review_masks
from vectorstudio.scientific_objects import export_selection
from vectorstudio.canvas_pick import hits
from vectorstudio._free_svg.validate_vector_svg import audit_svg

PIN="7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69"
UPSTREAM="2b90b9f5ceec907a1c18123530e92e794ad901a4"
def delta(a,b):
    return np.any(np.asarray(a)!=np.asarray(b),axis=2)

def object_ops(svg,key,hint,mask,out):
    d=SVGDocument(svg);state=xml(d.root);before=d.preview()
    r={"operations":{},"semantic_completeness_verified":False}
    def check(name,fn):
        try:r["operations"][name]={"status":"pass",**fn()}
        except Exception as exc:r["operations"][name]={"status":"fail","reason":str(exc)[:300]}
    def reset():
        if not d.undo() or xml(d.root)!=state:raise AssertionError("Undo mismatch")
    def remove():
        d.delete_objects([key]);im=d.preview();im.save(out/"deleted.png");changed=delta(before,im)
        if not changed.any() or (changed&~mask).any():raise AssertionError("Deletion failed or affects outside mask")
        reset()
        r.update({"sam_mask_pixels":int(mask.sum()),"removed_pixels":int(changed.sum()),
                  "sam_visible_change_fraction":float((changed&mask).sum()/mask.sum()),
                  "common_polygon_pixels":int(hint.sum()),"common_polygon_changed_pixels":int((hint&changed).sum()),
                  "common_polygon_visible_change_fraction":float((hint&changed).sum()/hint.sum()),
                  "changed_outside_original_polygon":int((changed&~hint).sum())})
        yy,xx=np.where(changed);idx=np.linspace(0,len(xx)-1,min(12,len(xx)),dtype=int)
        r["click_samples"]=len(idx)
        r["click_hits"]=sum(key in hits(d,float(xx[i])+.5,float(yy[i])+.5,before.size,limit=1) for i in idx)
        return {"outside_mask_changed_pixels":0,"undo_exact":True}
    def move_scale():
        d.move_many([key],15,0);im=d.preview();im.save(out/"moved.png")
        if not delta(before,im).any():raise AssertionError("Move made no visible change")
        reset();b=d.visible_box(key)
        if b is None:raise AssertionError("Missing visible box")
        d.transform_many([key],sx=.8,sy=.8,pivot=((b[0]+b[2])/2,(b[1]+b[3])/2))
        im=d.preview();im.save(out/"scaled.png")
        if not delta(before,im).any():raise AssertionError("Scale made no visible change")
        reset();return {"undo_exact":True}
    def duplicate():
        new,=d.duplicate_objects([key],20,0);d.preview().save(out/"duplicated.png")
        d.delete_objects([new])
        if delta(before,d.preview()).any():raise AssertionError("Original changed after deleting copy")
        if not d.undo() or not d.undo() or xml(d.root)!=state:raise AssertionError("Duplicate undo mismatch")
        return {"undo_exact":True}
    def export():
        p=out/"object.svg";export_selection(d,[key],p);facts=audit_svg(p,strict_ids=True,allow_raster=False)
        if facts["status"]!="PASS":raise AssertionError("Invalid standalone SVG")
        SVGDocument(p).preview().save(out/"object.png")
        return {"vector_elements":facts["vector_element_count"],"raster_nodes":facts["raster_node_count"]}
    def click():
        if r.get("click_samples",0)==0 or r.get("click_hits",0)!=r["click_samples"]:
            raise AssertionError("Not all visible pixel samples select the group")
        return {"hits":r["click_hits"],"samples":r["click_samples"]}
    for name,fn in (("delete",remove),("click",click),("move_scale",move_scale),("duplicate_delete",duplicate),("export_svg",export)):
        # Each operation must start from the exact original state, even after a failure.
        d=SVGDocument(svg);check(name,fn)
    r["operations_passed"]=sum(x["status"]=="pass" for x in r["operations"].values())
    r["all_operations_passed"]=r["operations_passed"]==5
    return r

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--checkpoint",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args(argv);out=a.output;out.mkdir()
    folder=Path(__file__).parent
    sample=next(x for x in json.loads((folder/"real_sci_corpus.json").read_text(encoding="utf-8")) if x["id"]==a.sample)
    ann=next(x for x in json.loads((folder/"corpus_object_regions.json").read_text(encoding="utf-8")) if x["id"]==a.sample)
    report={"sample":sample,"artifact_run_id":47832283093,"actual_model_inference":False,"semantic_completeness_verified":False,"prompt_source":"same manual development polygons; no independent expert ground truth","total_prompts":len(ann["regions"]),"objects":{}}
    def save():
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print("CORPUS_SAM_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    try:
        raw=a.input/"publisher-image.bin";svg=a.input/"cell64.svg"
        if sha(raw)!=sample["sha256"] or sha(svg)!=ann["svg_sha256"]:raise ValueError("Archived source or SVG digest differs")
        if sha(a.checkpoint)!=PIN:raise ValueError("Checkpoint digest differs")
        ref=out/"original.png"
        with Image.open(raw) as im:
            if list(im.size)!=sample["dimensions"]:raise ValueError("Source canvas differs")
            im.convert("RGBA").save(ref)
        original=SVGDocument(svg);state=xml(original.root)
        if list(original.preview().size)!=sample["dimensions"]:raise ValueError("SVG canvas mismatch")
        manifest={"version":1,"reference_sha256":sha(ref),"source_sha256":sha(svg),"canvas":sample["dimensions"],"regions":ann["regions"],"unresolved":[],"review_required":True}
        (out/"proposal.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
        import torch
        torch.set_num_threads(2);torch.set_num_interop_threads(1)
        start=time.perf_counter();predictor=load_predictor(a.checkpoint,CONFIGS[0],"cpu")
        with torch.inference_mode():binding,entries,im=refine(ref,svg,manifest,predictor,confirmed=True)
        report["actual_model_inference"]=True;report["elapsed_cpu_seconds_including_load"]=time.perf_counter()-start
        if sha(a.checkpoint)!=PIN:raise ValueError("Checkpoint changed")
        masks=save_masks(out/"masks",binding,entries,im,provenance={"provider":"official_local_sam2","config":CONFIGS[0],"checkpoint_sha256":PIN,"device":"cpu","upstream_commit":UPSTREAM,"torch":torch.__version__})
        report["mask_rows"]=masks["regions"];report["mask_count"]=sum(m is not None for _,m,_ in entries)
        save()
        if not report["mask_count"]:raise ValueError("No accepted SAM masks")
        path=out/"masks/masks.json";review_masks(ref,svg,path)
        result=apply_masks(ref,svg,path,out/"grouped",confirmed=True)
        final_path=out/"grouped/grouped.svg";final=SVGDocument(final_path)
        if delta(original.preview(),final.preview()).any():raise AssertionError("Grouping changed original pixels")
        report["group_rows"]=result["regions"];report["grouping_pixel_exact"]=True
        hints={r["id"]:m for r,m,_ in reviewed(ann["regions"],im.size)}
        actual={r["id"]:m for r,m,_ in entries if m is not None}
        for row in result["regions"]:
            k=row["id"]
            if row["status"]!="partial_group":
                report["objects"][k]={"status":"unresolved","reason":row.get("reason")}
                continue
            case=out/k;case.mkdir()
            try:report["objects"][k]={"status":"measured",**object_ops(final_path,row["group_id"],hints[k],actual[k],case)}
            except Exception as exc:report["objects"][k]={"status":"error","reason":str(exc)[:300]}
            save()
        for r in ann["regions"]:
            report["objects"].setdefault(r["id"],{"status":"unresolved","reason":"no accepted mask"})
        report["groups"]=sum(r["status"]=="partial_group" for r in result["regions"])
        report["all_operations_passed_count"]=sum(bool(x.get("all_operations_passed")) for x in report["objects"].values())
        report["source_unchanged"]=sha(svg)==ann["svg_sha256"] and sha(raw)==sample["sha256"] and xml(SVGDocument(svg).root)==state
        report["status"]="pass" if report["all_operations_passed_count"]==report["total_prompts"] and report["source_unchanged"] else "incomplete"
    except Exception as exc:report.update(status="blocked_or_failed",reason=str(exc)[:500])
    save();return 0 if report["status"]=="pass" else 1

if __name__=="__main__":raise SystemExit(main())
