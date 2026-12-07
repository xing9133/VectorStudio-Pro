"""Optional local SAM 2 refinement, native binary mask handoff and removal proofs.

No model download, installation, external inference or automatic approval.
The existing AI proposal supplies open-category prompts; SAM only segments.
"""
import argparse,json,math,re
from pathlib import Path
from copy import deepcopy
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import binary_dilation,distance_transform_edt
from .semantic_ai import prepare,review_manifest
from .semantic_regions import reviewed,plan_items,same
from .svg_document import SVGDocument,render,xml,white,tag
from .engine import read_diagram
from tempfile import TemporaryDirectory
from .fusion import sha
from .local_svg_patch import parse

CONFIGS=("configs/sam2.1/sam2.1_hiera_t.yaml","configs/sam2.1/sam2.1_hiera_s.yaml","configs/sam2.1/sam2.1_hiera_b+.yaml","configs/sam2.1/sam2.1_hiera_l.yaml")

def load_predictor(checkpoint,config,device):
    if config not in CONFIGS or device not in ("cpu","cuda"):raise ValueError("Select supported local SAM 2.1 config/device")
    checkpoint=Path(checkpoint)
    if not checkpoint.is_file() or checkpoint.is_symlink():raise ValueError("Select a trusted existing SAM 2.1 checkpoint")
    try:
        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor
    except ImportError as e:raise RuntimeError("Install official SAM 2 in the local Python environment first") from e
    return SAM2ImagePredictor(build_sam2(config,str(checkpoint.resolve()),device=device))

def normalize_model_masks(masks,shape):
    """Official SAM2 predicts float32 0/1 masks when return_logits=False.
    Accept binary numeric masks only; do not silently threshold logits.
    """
    a=np.asarray(masks)
    if a.ndim!=3 or a.shape[1:]!=shape or not 1<=len(a)<=3:
        raise ValueError(f"Invalid SAM mask shape: {a.shape}; expected up to 3 masks of {shape}")
    if a.dtype==np.bool_:return a
    if a.dtype.kind not in "fiu" or not np.isfinite(a).all() or not np.all((a==0)|(a==1)):
        raise ValueError("SAM output is not binary; request masks with return_logits=False")
    return a.astype(np.bool_)


def choose_mask(masks,scores,hint):
    masks=np.asarray(masks);scores=np.asarray(scores)
    if masks.ndim!=3 or masks.shape[1:]!=hint.shape or not 1<=len(masks)<=3 or scores.shape!=(len(masks),) or masks.dtype!=np.bool_ or not np.isfinite(scores).all():
        raise ValueError("Invalid SAM mask response")
    # A rough polygon is only a prompt, not ground truth. Refuse candidates
    # too far from it; do not crop predicted anatomy to the rough polygon.
    guard=binary_dilation(hint,iterations=12);choices=[]
    for i,(mask,score) in enumerate(zip(masks,scores)):
        area=int(mask.sum())
        if area<16 or mask.mean()>.4:continue
        overlap=int((mask&hint).sum());union=int((mask|hint).sum())
        iou=overlap/union;outside=int((mask&~guard).sum())/area
        if iou<.35 or outside>.15:continue
        choices.append((float(score),iou,-i,mask.copy(),outside))
    if not choices:return None
    score,iou,_,mask,outside=max(choices,key=lambda v:v[:3])
    return mask,{"model_score":score,"proposal_iou":iou,"outside_guard_fraction":outside}

def refine(source,svg,manifest,predictor,*,confirmed=False):
    if confirmed is not True:raise ValueError("Review rough proposals first")
    im,doc,binding=prepare(source,svg)
    review_manifest(source,svg,manifest)
    if not manifest["regions"]:raise ValueError("No objects")
    hints=reviewed(manifest["regions"],im.size)
    predictor.set_image(np.array(white(im.convert("RGBA")),dtype=np.uint8,copy=True))
    entries=[];occupied=np.zeros((im.height,im.width),bool)
    for row,hint,box in hints:
        # Deepest interior point is a geometric positive prompt, not a
        # learned semantic decision. Keep original polygon for provenance.
        y,x=np.unravel_index(np.argmax(distance_transform_edt(hint)),hint.shape)
        masks,scores,_=predictor.predict(point_coords=np.asarray([[x,y]],dtype=np.float32),point_labels=np.asarray([1],dtype=np.int32),box=np.asarray([box[0],box[1],box[2]-1,box[3]-1],dtype=np.float32),multimask_output=True,return_logits=False)
        raw=np.asarray(masks)
        response={"model_mask_dtype":str(raw.dtype),"model_mask_shape":list(raw.shape)}
        masks=normalize_model_masks(raw,hint.shape)
        result=choose_mask(masks,scores,hint)
        if result is None:entries.append((row,None,{"status":"unresolved","reason":"no bounded mask candidate",**response}));continue
        mask,quality=result
        if (mask&occupied).any():
            entries.append((row,None,{"status":"unresolved","reason":"overlaps another proposed mask",**response,**quality}));continue
        occupied|=mask;entries.append((row,mask,{"status":"candidate","mask_pixels":int(mask.sum()),**response,**quality}))
    if sha(source)!=binding["reference_sha256"] or sha(svg)!=binding["source_sha256"]:raise ValueError("Source changed")
    return binding,entries,im

def mask_preview(im,mask):
    base=white(im.convert("RGBA"));a=np.array(base)
    color=np.array([30,155,190],dtype=np.float32)
    a[mask]=(a[mask]*.55+color*.45).astype(np.uint8)
    return Image.fromarray(a)

def save_masks(folder,binding,entries,im,*,provenance):
    folder=Path(folder)
    if folder.exists() or folder.is_symlink() or not folder.parent.is_dir():raise ValueError("Choose new mask directory")
    folder.mkdir();rows=[]
    for i,(r,m,quality) in enumerate(entries):
        row={"id":r["id"],"label":r["label"],"quality":quality}
        if m is not None:
            name=f"mask-{i+1:02d}.png";p=folder/name
            Image.fromarray(m.astype(np.uint8)*255).save(p)
            row.update(file=name,sha256=sha(p))
            mask_preview(im,m).save(folder/f"review-{i+1:02d}.png")
        rows.append(row)
    manifest={"version":1,**binding,"provenance":provenance,"regions":rows}
    (folder/"masks.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    return manifest

def load_masks(source,svg,path):
    im,doc,binding=prepare(source,svg);path=Path(path)
    with path.open("rb") as f:m=parse(f.read(65537))
    if not isinstance(m,dict) or set(m)!={"version","reference_sha256","source_sha256","canvas","provenance","regions"} or type(m["version"]) is not int or m["version"]!=1 or any(m[k]!=v for k,v in binding.items()):
        raise ValueError("Invalid or stale mask manifest")
    rows=m["regions"]
    if not isinstance(rows,list) or not 1<=len(rows)<=24 or len(rows)*im.width*im.height>64_000_000:raise ValueError("Invalid mask budget")
    items=[];seen=set();occupied=np.zeros((im.height,im.width),bool)
    for r in rows:
        if not isinstance(r,dict) or set(r) not in ({"id","label","quality"},{"id","label","quality","file","sha256"}):raise ValueError("Invalid mask entry")
        k,label=r["id"],r["label"]
        if not isinstance(k,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}",k) or k in seen or not isinstance(label,str) or not label.strip() or len(label)>100 or any(ord(c)<32 for c in label):raise ValueError("Invalid mask identity")
        seen.add(k)
        if "file" not in r:continue
        name=r["file"]
        if not isinstance(name,str) or not re.fullmatch(r"mask-[0-9]{2}\.png",name):raise ValueError("Invalid local mask name")
        p=path.parent/name
        if p.is_symlink() or not p.is_file() or p.stat().st_size>16*1024*1024 or sha(p)!=r["sha256"]:raise ValueError("Mask file changed")
        with Image.open(p) as image:
            if image.format!="PNG" or image.size!=im.size or image.mode!="L" or getattr(image,"n_frames",1)!=1:raise ValueError("Expected native grayscale mask PNG")
            a=np.array(image)
        if sha(p)!=r["sha256"] or not np.isin(a,[0,255]).all():raise ValueError("Mask must be binary and unchanged")
        mask=a==255
        if mask.sum()<16 or mask.mean()>.4 or (mask&occupied).any():raise ValueError("Invalid or overlapping mask")
        occupied|=mask;box=Image.fromarray(a).getbbox()
        items.append(({"id":k,"label":label},mask,box))
    if not items:raise ValueError("No accepted masks")
    return doc,binding,items

def review_masks(source,svg,path):
    """Current hash-checked masks, not stale saved screenshots."""
    doc,binding,items=load_masks(source,svg,path)
    im=read_diagram(source)
    if sha(source)!=binding["reference_sha256"]:raise ValueError("Reference changed")
    return [(r["label"],mask_preview(im,mask)) for r,mask,_ in items]

def plan_mask_groups(doc,items,*,deep_scan=True):
    """Compare conservative and local-component ownership per reviewed mask."""
    before=doc.preview();root=deepcopy(doc.root);rows=[]
    protected={n.get("id"):xml(n) for n in root.iter() if n.get("id") and (tag(n)=="text" or n.get("data-vs-scientific-object"))}
    occupied=np.zeros((before.height,before.width),bool)
    if not 1<=len(items)<=24 or len(items)*before.width*before.height>64_000_000:
        raise ValueError("Invalid mask budget")
    for r,m,b in items:
        if m.shape!=occupied.shape or m.dtype!=np.bool_ or m.sum()<16 or m.mean()>.4 or (m&occupied).any():
            raise ValueError("Invalid or overlapping masks")
        occupied|=m
    with TemporaryDirectory(prefix=".vs-mask-batch-") as tmp:
        p=Path(tmp)/"trial.svg"
        for item in items:
            p.write_bytes(xml(root));trial=SVGDocument(p)
            first,fr=plan_items(trial,[item],precise_masks=True)
            baseline=fr["regions"][0]
            alt,ar=plan_items(trial,[item],precise_masks=True,local_components=True)
            local=ar["regions"][0]
            candidates=[(first,baseline),(alt,local)]
            previous=max((baseline,local),key=lambda f:f.get("visible_pixels",0))
            deep=None
            # Same mask, same original document, more candidate examinations.
            # No relaxation of footprint containment or render proof.
            if deep_scan and previous.get("visible_mask_coverage",0)<.85 and local.get("footprint_budget_skips",0)>0:
                extra,rr=plan_items(trial,[item],precise_masks=True,local_components=True,footprint_limit=1000)
                deep=rr["regions"][0];candidates.append((extra,deep))
            alternatives=sorted(candidates,key=lambda pair:pair[1].get("visible_pixels",0),reverse=True)
            row=dict(baseline)
            for candidate,facts in alternatives:
                if facts["status"]!="partial_group":continue
                by_id={n.get("id"):n for n in candidate.iter() if n.get("id")}
                if any(k not in by_id or xml(by_id[k])!=v for k,v in protected.items()):continue
                row=dict(facts);key=row["group_id"]
                by_id[key].set("data-vs-scientific-object","candidate")
                protected[key]=xml(by_id[key]);root=candidate;break
            else:
                row={"id":item[0]["id"],"label":item[0]["label"],"status":"unresolved","reason":baseline.get("reason","protected object or text would change")}
            row["baseline_visible_pixels"]=baseline.get("visible_pixels",0)
            row["local_160_visible_pixels"]=local.get("visible_pixels",0)
            row["deep_scan_attempted"]=deep is not None
            row["deep_scan_visible_pixels"]=deep.get("visible_pixels",0) if deep is not None else None
            row["deep_scan_status"]=deep["status"] if deep is not None else "not_needed"
            row["deep_scan_footprint_tests"]=deep.get("footprint_tests",0) if deep is not None else 0
            row["semantic_completeness_verified"]=False
            rows.append(row)
    if not same(before,render(root)):raise ValueError("Mask grouping changed original pixels")
    for row,(_,m,_) in zip(rows,items):
        if row["status"]!="partial_group":continue
        q=deepcopy(root);q.remove(next(n for n in q if n.get("id")==row["group_id"]))
        delta=np.any(np.asarray(before)!=np.asarray(render(q)),axis=2)
        if not delta.any() or (delta&~m).any():raise ValueError("Final group affects pixels outside its mask")
        row["final_visible_pixels"]=int(delta.sum());row["final_outside_changed_pixels"]=0
    return root,{"regions":rows,"pixel_exact":True,"pixel_masks_used":True,
                 "semantic_completeness_verified":False,"complete_object_extraction_verified":False,
                 "publication_ready":False}


def apply_masks(source,svg,path,output,*,confirmed=False):
    if confirmed is not True:raise ValueError("Review each pixel mask and explicitly confirm")
    output=Path(output)
    if output.exists() or output.is_symlink() or not output.parent.is_dir():raise ValueError("Choose new output directory")
    doc,binding,items=load_masks(source,svg,path)
    root,report=plan_mask_groups(doc,items)
    if sha(source)!=binding["reference_sha256"] or sha(svg)!=binding["source_sha256"]:raise ValueError("Source changed")
    output.mkdir();p=output/"grouped.svg";p.write_bytes(xml(root))
    final=SVGDocument(p);before=doc.preview()
    if not same(before,final.preview()):raise ValueError("Reopen pixel check failed")
    final.preview().save(output/"preview.png");masks={r["id"]:m for r,m,_ in items}
    for i,row in enumerate(report["regions"]):
        if row["status"]!="partial_group":continue
        mask=masks[row["id"]];copy=deepcopy(final.root)
        group=next(n for n in copy if n.get("id")==row["group_id"]);copy.remove(group)
        removed=render(copy);delta=np.any(np.asarray(before)!=np.asarray(removed),axis=2)
        # Remaining mask pixels are a diagnostic only: background, occluded
        # pixels and mask errors also contribute, not just leftover fragments.
        removed.save(output/f"removed-{i+1:02d}.png")
        mask_preview(removed,mask&~delta).save(output/f"uncovered-{i+1:02d}.png")
    report.update({"reviewed_pixel_masks":True,"complete_object_extraction_verified":False,"uncovered_pixels_are_diagnostic_not_residual_truth":True})
    (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="action",required=True)
    r=sub.add_parser("refine");r.add_argument("reference",type=Path);r.add_argument("svg",type=Path);r.add_argument("manifest",type=Path);r.add_argument("--checkpoint",type=Path,required=True);r.add_argument("--config",choices=CONFIGS,default=CONFIGS[0]);r.add_argument("--device",choices=("cpu","cuda"),default="cpu");r.add_argument("--confirmed",action="store_true",required=True);r.add_argument("--output",type=Path,required=True)
    a=sub.add_parser("apply");a.add_argument("reference",type=Path);a.add_argument("svg",type=Path);a.add_argument("manifest",type=Path);a.add_argument("--confirmed",action="store_true",required=True);a.add_argument("--output",type=Path,required=True)
    v=sub.add_parser("review");v.add_argument("reference",type=Path);v.add_argument("svg",type=Path);v.add_argument("manifest",type=Path);v.add_argument("--output",type=Path,required=True)
    args=p.parse_args(argv)
    if args.output.exists() or args.output.is_symlink() or not args.output.parent.is_dir():raise ValueError("Choose new output directory")
    if args.action=="refine":
        with args.manifest.open("rb") as f:m=parse(f.read(65537))
        review_manifest(args.reference,args.svg,m)
        checkpoint_digest=sha(args.checkpoint)
        predictor=load_predictor(args.checkpoint,args.config,args.device)
        binding,entries,im=refine(args.reference,args.svg,m,predictor,confirmed=args.confirmed)
        if sha(args.checkpoint)!=checkpoint_digest:raise ValueError("Checkpoint changed during inference")
        result=save_masks(args.output,binding,entries,im,provenance={"provider":"local_sam2","config":args.config,"checkpoint_sha256":checkpoint_digest,"device":args.device})
    elif args.action=="review":
        rows=review_masks(args.reference,args.svg,args.manifest);args.output.mkdir()
        for i,(label,im) in enumerate(rows):im.save(args.output/f"review-{i+1:02d}.png")
        result={"review_only":True,"labels":[label for label,_ in rows]}
        (args.output/"labels.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    else:result=apply_masks(args.reference,args.svg,args.manifest,args.output,confirmed=args.confirmed)
    print(json.dumps(result,ensure_ascii=False));return 0
if __name__=="__main__":raise SystemExit(main())
