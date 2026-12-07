"""Measure proposal localization against a fixed development annotation set.

This is not biological ground truth. Imported JSON is not proof of a model call.
Unmatched proposals may represent valid objects outside the six target glyphs.
"""
import argparse,json,re
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment
from .semantic_regions import reviewed
from .semantic_ai import review_manifest,import_reply,propose
from .fusion import sha

def evaluate(regions,targets,size,*,threshold=.5):
    if not 0<threshold<=1:raise ValueError("IoU threshold must be in (0,1]")
    a=reviewed(regions,size) if regions else []
    b=reviewed(targets,size)
    scores=np.zeros((len(b),len(a)),float)
    for i,(_,m,_) in enumerate(b):
        for j,(_,n,_) in enumerate(a):
            scores[i,j]=np.count_nonzero(m&n)/np.count_nonzero(m|n)
    # Maximize the number of threshold-qualified unique matches before IoU.
    rr,cc=linear_sum_assignment(-((scores>=threshold)*(len(b)+1)+scores))
    match={int(i):int(j) for i,j in zip(rr,cc) if scores[i,j]>=threshold}
    rows=[]
    for i,(target,_,_) in enumerate(b):
        j=match.get(i);proposal=a[j][0] if j is not None else None
        rows.append({"target_id":target["id"],"target_label":target["label"],"matched":proposal is not None,
                     "proposal_id":proposal["id"] if proposal else None,"proposal_label":proposal["label"] if proposal else None,
                     "iou":float(scores[i,j]) if j is not None else 0.,
                     "best_spatial_iou":float(scores[i].max()) if a else 0.})
    return {"threshold":threshold,"target_count":len(b),"proposal_count":len(a),"matched_targets":len(match),
            "target_localization_recall":len(match)/len(b),"mean_matched_iou":float(np.mean([r["iou"] for r in rows if r["matched"]])) if match else None,
            "unmatched_proposal_ids":[r["id"] for j,(r,_,_) in enumerate(a) if j not in match.values()],
            "label_correctness_verified":False,"ground_truth_verified":False,"rows":rows}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference",type=Path);p.add_argument("svg",type=Path);p.add_argument("targets",type=Path)
    p.add_argument("--output",type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reply",type=Path);mode.add_argument("--provider",choices=("codex","deepseek"))
    p.add_argument("--codex",type=Path);p.add_argument("--consent",action="store_true")
    a=p.parse_args(argv)
    if a.output.exists() or not a.output.parent.is_dir():raise ValueError("Choose a new output directory")
    if a.targets.stat().st_size>65536:raise ValueError("Targets exceed size limit")
    targets=json.loads(a.targets.read_text(encoding="utf-8"))
    if sha(a.reference)!=targets["source_sha256"]:raise ValueError("Reference must match the exact annotated publisher bytes")
    if a.reply:m,t,preview=import_reply(a.reference,a.svg,a.reply)
    else:m,t,preview=propose(a.reference,a.svg,provider=a.provider,binary=a.codex,consent=a.consent)
    review_manifest(a.reference,a.svg,m)
    if m["canvas"]!=targets["canvas"]:raise ValueError("Annotation canvas mismatch")
    r=evaluate(m["regions"],targets["regions"],tuple(m["canvas"]))
    r.update({"annotation_status":targets.get("annotation_status"),"transport":t,"automatic_semantic_accuracy_verified":False,
              "unmatched_proposals_are_not_necessarily_false_positives":True})
    a.output.mkdir()
    for name,value in (("report.json",r),("proposal.json",m),("transport.json",t)):
        (a.output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
    preview.save(a.output/"review.png")
    print(json.dumps(r,ensure_ascii=False));return 0

if __name__=="__main__":raise SystemExit(main())
