"""R8 real registered mixed assembly and hybrid replacement, archived corpus.
Manual development regions, not a completed scientific illustration.
"""
import argparse,json
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np
from PIL import Image
from vectorstudio.fusion import sha,full_resolution_metrics
from vectorstudio.svg_document import SVGDocument,NS,xml,render,tag,white
from vectorstudio.mixed_reconstruction import new_document,add_region,text_candidate,add_text,add_guided,canvas
from vectorstudio.scientific_objects import propose_contour,apply_contour,export_selection
from vectorstudio.region_replace import propose,apply
from vectorstudio._free_svg.validate_vector_svg import audit_svg
from vectorstudio.manual_connector import attributes
from vectorstudio.pptx_export import preflight

def delta(a,b):return np.any(np.asarray(a)!=np.asarray(b),axis=2)
def load_region(folder,row):
    with Image.open(folder/"reference.png") as im:ref=im.convert("RGBA")
    with Image.open(folder/"preview.png") as im:preview=im.convert("RGBA")
    return {"report":row,"reference":ref,"preview":preview,"svg":(folder/"object.svg").read_bytes()}

def native_result(source,box,node):
    x,y,X,Y=box
    # The strict asset parser accepts drawing geometry, not internal editor
    # metadata. The straight connector in the assembly is parametric; the
    # inserted hybrid copy is a generic native path after normalization.
    from copy import deepcopy
    node=deepcopy(node)
    for k in ("data-vs-connector","data-vs-start","data-vs-end","data-vs-head"):node.attrib.pop(k,None)
    root=canvas((X-x,Y-y));root.set("viewBox",f"{x} {y} {X-x} {Y-y}");root.append(node)
    preview=render(root)
    ref=source.crop(box).convert("RGBA")
    ref.putalpha(255)
    return {"report":{"source_box":list(box)},"reference":ref,"preview":preview,"svg":xml(root)}

def report_export(doc,out,name):
    p=doc.export(out/(name+".svg"));doc.preview().save(out/(name+".png"))
    facts=audit_svg(p,strict_ids=True,allow_raster=False)
    row={"audit":facts["status"],"vector_nodes":facts["vector_element_count"],"raster_nodes":facts["raster_node_count"],"native_text":[n.text for n in doc.nodes.values() if tag(n)=="text"]}
    try:preflight(p.read_bytes());row["pptx_native_preflight"]="accepted_not_exported"
    except Exception as exc:row["pptx_native_preflight"]="rejected";row["pptx_reason"]=str(exc)[:500]
    if facts["status"]!="PASS" or facts["raster_node_count"]:raise ValueError("Invalid native SVG")
    return row

def main():
    p=argparse.ArgumentParser();p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--local",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    here=Path(__file__).parent
    sample=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
    raw=a.input/"publisher-image.bin";svg=a.input/"cell64.svg"
    if sha(raw)!=sample["sha256"] or sha(svg)!=ann["svg_sha256"]:raise ValueError("Pinned inputs changed")
    with Image.open(raw) as im:source=im.convert("RGBA")
    out=a.output;out.mkdir();source.save(out/"original.png")
    local={r["id"]:r for r in json.loads((a.local/"report.json").read_text())["objects"]}
    report={"sample":sample,"semantic_completeness_verified":False,"partial_assembly_not_full_reproduction":True,"assembly":[],"hybrid":[]}
    def save():
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    d=new_document(source.size);initial=xml(d.root);keys=[]
    for r in ann["regions"]:
        k=r["id"];row={"id":k}
        try:
            result=load_region(a.local/k,local[k]);before=xml(d.root)
            key=add_region(d,source,result,confirmed=True);after=xml(d.root)
            if not d.undo() or xml(d.root)!=before or not d.redo() or xml(d.root)!=after:raise ValueError("Assembly undo/redo differs")
            keys.append(key);row.update(status="pass",key=key)
        except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
        report["assembly"].append(row);save()
    # Actual published Sepsis label and horizontal link. These coordinates
    # were visually inspected on the exact 550x468 reference; no guessed biology.
    extras=[]
    if a.sample=="sepsis-aki":
        text_box=(235,16,310,47)
        arrow_box=(238,92,289,112)
        q=text_candidate(source,text_box,"Sepsis",family="sans-serif",weight="bold",color="#222222")
        extras.append(("sepsis-label",text_box,ET.Element("{"+NS+"}text",q["attrs"]),q))
        extras[-1][2].text="Sepsis"
        arrow=attributes((239,102),(286,102),kind="filled_arrow",color="#b7b7b7",width=4.,head=12.)
        extras.append(("horizontal-arrow",arrow_box,ET.Element("{"+NS+"}path",arrow),None))
        for name,box,node,q in extras:
            row={"id":name}
            try:
                before=xml(d.root)
                if q:key=add_text(d,source,q,confirmed=True)
                else:key=d.add_connector((239,102),(286,102),kind="filled_arrow",color="#b7b7b7",width=4.,head=12.)
                after=xml(d.root)
                if not d.undo() or xml(d.root)!=before or not d.redo() or xml(d.root)!=after:raise ValueError("Native element undo/redo differs")
                keys.append(key);row.update(status="pass",key=key)
            except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
            report["assembly"].append(row);save()
    report["assembly_export"]=report_export(d,out,"assembly")
    report["assembly_visible_canvas_fraction"]=float((np.asarray(d.preview())[:,:,3]>0).mean())
    # Verify independent movement and undo of every assembled object in situ.
    ops=[]
    for key in keys:
        before=xml(d.root)
        try:
            d.move_many([key],3,0)
            if not d.undo() or xml(d.root)!=before:raise ValueError("Move undo differs")
            ops.append({"key":key,"pass":True})
        except Exception as exc:ops.append({"key":key,"pass":False,"reason":str(exc)[:300]})
    report["assembly_moves"]=ops;save()
    full=SVGDocument(svg);baseline=full.preview()
    for r in ann["regions"]:
        k=r["id"];row={"id":k}
        try:
            result=load_region(a.local/k,local[k])
            old=propose_contour(full,[tuple(p) for p in r["polygon"]],r["label"],region_id=k)
            key=apply_contour(full,old,confirmed=True);state=xml(full.root)
            patch=propose(full,source,[key],result)
            new=apply(full,patch,confirmed=True);after=xml(full.root)
            if not full.undo() or xml(full.root)!=state or not full.redo() or xml(full.root)!=after:raise ValueError("Hybrid undo/redo differs")
            row.update(status="pass",key=new,outside_changed_pixels=patch["outside_changed_pixels"])
        except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
        report["hybrid"].append(row);save()
    # Attempt native text / arrow replacement on whole trace using explicit
    # rough rectangle candidate selection, retain failures rather than overlay
    # a duplicate on the old image. A successful pixel check is not proof of
    # correct old background restoration.
    for name,box,node,q in extras:
        row={"id":name}
        try:
            x,y,X,Y=box
            old=propose_contour(full,[(x,y),(X,y),(X,Y),(x,Y)],name,region_id=name)
            key=apply_contour(full,old,confirmed=True)
            result=native_result(source,box,node)
            patch=propose(full,source,[key],result);new=apply(full,patch,confirmed=True)
            row.update(status="pass",key=new,outside_changed_pixels=patch["outside_changed_pixels"])
        except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
        report["hybrid"].append(row);save()
    report["hybrid_export"]=report_export(full,out,"hybrid")
    report["whole_image_metrics_before"]=full_resolution_metrics(source,baseline)
    report["whole_image_metrics_after"]=full_resolution_metrics(source,full.preview())
    report["original_unchanged"]=sha(raw)==sample["sha256"] and sha(svg)==ann["svg_sha256"]
    report["status"]="pass" if report["original_unchanged"] and all(r["status"]=="pass" for r in report["assembly"]+report["hybrid"]) and all(r["pass"] for r in ops) else "incomplete"
    save();print("MIXED_REAL_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report["status"]=="pass" else 1
if __name__=="__main__":raise SystemExit(main())
