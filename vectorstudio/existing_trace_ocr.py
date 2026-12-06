"""Recover reviewed OCR labels on compatible existing flat Cell SVG.

This is intentionally conservative: no inference that a uniform background
guarantees absence of biological structures. Review all proposed replacements.
No whole-image retracing, remote model, or source mutation.
"""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from .svg_document import SVGDocument,white,xml,tag
from .manual_label_layers import plan,intersects
from .text_table import validate_format,apply_ocr_formats
from .fusion import sha
from . import ocr

def propose_rows(doc,rows):
    if len(rows)>200:raise ValueError("保留底稿模式最多200条批准文字；请分批核对或使用普通回填")
    image=np.asarray(white(doc.preview()));H,W=image.shape[:2]
    candidates=[];skipped=[]
    for row in rows:
        key=row["id"];pts=row["ocr_polygon"]
        x,y,X,Y=math.floor(min(p[0] for p in pts)),math.floor(min(p[1] for p in pts)),math.ceil(max(p[0] for p in pts)),math.ceil(max(p[1] for p in pts))
        def reject(reason):skipped.append({"id":key,"reason":reason})
        if not(3<=x<X<=W-3 and 3<=y<Y<=H-3) or X-x<5 or Y-y<5:
            reject("label touches edge or too small");continue
        # Rotated text, vertical text and skewed boxes cannot use horizontal
        # native labels with a flat clearing rectangle.
        if any(min(abs(px-x),abs(px-X))>2 or min(abs(py-y),abs(py-Y))>2 for px,py in pts):
            reject("non-axis-aligned OCR polygon");continue
        box=[x-1,y-1,X+1,Y+1];a,b,A,B=box
        ring=np.concatenate([image[b-2:b,a-2:A+2].reshape(-1,3),
            image[B:B+2,a-2:A+2].reshape(-1,3),image[b:B,a-2:a].reshape(-1,3),image[b:B,A:A+2].reshape(-1,3)])
        bg=np.median(ring,axis=0).astype(int)
        delta=np.max(np.abs(ring.astype(int)-bg),axis=1)
        if np.mean(delta<=8)<.97 or delta.max()>28:
            reject("nonuniform surrounding background");continue
        text=row["content"]
        if not text.strip() or len(text)>200:
            reject("label exceeds supported plain-text size");continue
        fmt=validate_format(row.get("vs_text_style",{}))
        # Choose a reasonable editable font; deliberately do not copy glyph
        # contours. Estimate dark/light ink from high-contrast interior pixels.
        inside=image[y:Y,x:X].reshape(-1,3).astype(int)
        dist=np.max(np.abs(inside-bg),axis=1);ink=inside[dist>=max(24,np.percentile(dist,80))]
        if len(ink)<3:
            reject("insufficient visible text contrast");continue
        fg=np.median(ink,axis=0).astype(int)
        color=lambda v:"#"+"".join(f"{int(i):02x}" for i in v)
        size=float(fmt.get("font_size",min(160,max(4,min((Y-y)*.82,(X-x)/max(1,len(text)*.66))))))
        if not 4<=size<=160:
            reject("font size exceeds supported local restoration range");continue
        candidates.append((row,{"id":key,"box":box,"background":color(bg),"text":text,
            "x":x,"y":min(Y,max(y,y+(Y-y)*.83)),"size":size,"fill":fmt.get("fill",color(fg)),
            "weight":fmt.get("font_weight","normal")}))
    # Reject both members of an overlap instead of arbitrarily clearing one.
    collisions=set()
    for i,(_,a) in enumerate(candidates):
        for j in range(i+1,len(candidates)):
            if intersects(a["box"],candidates[j][1]["box"]):collisions.update((i,j))
    result=[]
    for i,item in enumerate(candidates):
        if i in collisions:skipped.append({"id":item[0]["id"],"reason":"overlapping text rectangles"})
        else:result.append(item)
    if len(result)>200:raise ValueError("保留底稿模式最多处理200条；请减少已批准文字")
    return result,skipped

def restore(source,review,base_svg,output):
    source,review,base_svg,output=map(Path,(source,review,base_svg,output))
    if output.exists() or output.is_symlink():raise FileExistsError(output)
    identity=ocr._identity(source);manifest=ocr._json(review);approved=ocr._approved(manifest,identity)
    wanted={r["id"] for r in approved};rows=[r for r in manifest["text_elements"] if r["id"] in wanted and r["approved"]]
    digest=sha(base_svg);doc=SVGDocument(base_svg);before=doc.preview()
    from .engine import read_diagram
    if read_diagram(source).size!=before.size or tuple(doc.viewbox)!=(0,0,*before.size):
        raise ValueError("参考图与现有 SVG 必须精确对齐")
    if any(tag(n)=="text" for n in doc.nodes.values()):
        raise ValueError("此模式仅用于未恢复文字的原始平坦 SVG；已有原生文字请直接编辑")
    accepted,skipped=propose_rows(doc,rows)
    if not accepted:raise ValueError("没有适合纯色背景局部恢复的文字；请选择普通 OCR 回填或手动编辑")
    try:_,root,report=plan(doc,[r for _,r in accepted],family="Arial")
    except ValueError as exc:raise ValueError("当前 SVG 不符合平坦局部恢复条件；可使用普通 OCR 生成新图："+str(exc)) from exc
    kept=set(report["accepted_ids"]);by_id={row["id"]:row for row,_ in accepted}
    skipped+=report["rejected"]
    # Keep OCR row IDs for the existing table and exact reviewed text checks.
    ids={n.get("id") for n in root.iter()}
    for node in root.iter():
        if tag(node)!="text":continue
        old=node.get("id","");key=old.removeprefix("vs-text-")
        if key not in kept or key in ids:raise ValueError("Unexpected native label ID collision")
        node.set("id",key);ids.add(key)
    with TemporaryDirectory(prefix=".vs-local-labels-",dir=output.parent) as tmp:
        p=Path(tmp)/"candidate.svg";p.write_bytes(xml(root))
        apply_ocr_formats(p,[by_id[k] for k in kept])
        result=SVGDocument(p);after=result.preview()
        observed={k:"".join(n.itertext()) for k,n in result.nodes.items() if tag(n)=="text"}
        if observed!={k:by_id[k]["content"] for k in kept}:raise ValueError("Restored text differs from reviewed content")
        include=np.ones((before.height,before.width),bool)
        for row,r in accepted:
            if row["id"] in kept:
                x,y,X,Y=r["box"];include[y:Y,x:X]=False
        if before.size!=after.size:raise ValueError("Canvas changed")
        delta=np.any(np.asarray(before)!=np.asarray(after),axis=2)
        outside=int((delta&include).sum())
        # Local path booleans and antialiasing may differ slightly at the
        # rectangle edge. Reject meaningful spill beyond the approved boxes.
        if outside>32:raise ValueError(f"框外 {outside} 像素变化，超过32像素保护阈值；未生成结果。请缩小字号或改用普通回填。")
        if sha(base_svg)!=digest or ocr._identity(source)!=identity:raise ValueError("Source changed")
        ocr._publish(p,output)
    return {"restored_labels":len(kept),"engine":"existing-flat-svg","preserved_existing_trace":True,
        "source_sha256":digest,"local_label_report":{"accepted_ids":sorted(kept),"skipped":skipped,
        "outside_changed_pixels":outside,"strict_outside_exact":outside==0,"requires_visual_review":True}}
