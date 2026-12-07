"""Measure repeated native picking and real local SAM reuse, with equality proof."""
import argparse,json,time,statistics
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image
from vectorstudio.fusion import sha
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.canvas_pick import hits,render

def picks(a,source,ann):
    d=SVGDocument(a.input/"cell64.svg");before=xml(d.root)
    points=[(sum(x for x,y in r["polygon"])/len(r["polygon"]),sum(y for x,y in r["polygon"])/len(r["polygon"])) for r in ann["regions"]]
    expected=[];report={}
    for mode in ("cold","warm"):
        times=[];values=[]
        with patch("vectorstudio.canvas_pick.render",wraps=render) as spy:
            for i in range(5):
                for x,y in points:
                    if mode=="cold":d._pick_bounds_cache=None
                    start=time.perf_counter();keys=hits(d,x,y,source.size,limit=1);times.append((time.perf_counter()-start)*1000);values.append(keys)
            report[mode]={"median_ms":statistics.median(times),"renders":spy.call_count,"samples":len(times)}
        if mode=="cold":expected=values
        elif expected!=values:raise ValueError("Picking result changed")
    if xml(d.root)!=before:raise ValueError("Picking changed source SVG")
    return {"exact_hits":True,"measurements":report,"points":points}

def sam(a,source,ann):
    import torch
    from vectorstudio.semantic_masks import CONFIGS,load_predictor
    from vectorstudio.sam_session import SamSession
    from vectorstudio.region_mask import predict_box
    from vectorstudio.semantic_regions import reviewed
    if sha(a.checkpoint)!="7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69":raise ValueError("Checkpoint changed")
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    boxes=[tuple(map(int,box)) for _,_,box in reviewed(ann["regions"],source.size)]
    report={};reference=[]
    for mode in ("fresh","reuse"):
        times=[];results=[];loads=[]
        def load(*args):
            loads.append(1);return load_predictor(*args)
        session=SamSession(load)
        try:
            for box in boxes:
                if mode=="fresh":session.clear()
                start=time.perf_counter()
                with torch.inference_mode():rows=session.run(a.checkpoint,CONFIGS[0],"cpu",lambda m:predict_box(source,box,m))
                times.append((time.perf_counter()-start)*1000)
                results.append([(r["mask"].copy(),r["model_index"],r["model_score"]) for r in rows])
            report[mode]={"loads":len(loads),"times_ms":times,"total_ms":sum(times)}
        finally:session.clear()
        if mode=="fresh":reference=results
        else:
            for old,new in zip(reference,results):
                if len(old)!=len(new) or any(not np.array_equal(x[0],y[0]) or x[1:]!=y[1:] for x,y in zip(old,new)):raise ValueError("SAM candidates changed")
    if report["reuse"]["loads"]!=1 or report["fresh"]["loads"]!=len(boxes):raise ValueError("Wrong load count")
    return {"exact_masks_scores":True,"measurements":report,"boxes":len(boxes)}

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--sample",required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--checkpoint",type=Path);a=p.parse_args()
    here=Path(__file__).parent
    row=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
    if sha(a.input/"publisher-image.bin")!=row["sha256"] or sha(a.input/"cell64.svg")!=ann["svg_sha256"]:raise ValueError("Pinned input changed")
    with Image.open(a.input/"publisher-image.bin") as im:source=im.convert("RGBA")
    report={"sample":a.sample,"pick":picks(a,source,ann)}
    if a.checkpoint:report["sam"]=sam(a,source,ann)
    a.output.mkdir(parents=True,exist_ok=True);(a.output/"p2-p3.json").write_text(json.dumps(report,indent=2))
    print("PICK_SAM_PERF_RESULT",json.dumps(report),flush=True)
if __name__=="__main__":main()
