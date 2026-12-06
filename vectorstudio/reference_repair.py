"""Reference-driven, isolated local reconstruction.

First conservative release: only text-free, independent root-level artwork
on an otherwise visually white/transparent crop. No automatic segmentation
or replacement of overlapping biological structures.
"""
import hashlib,math,re,tempfile,sys,json
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image,ImageChops
from .svg_document import SVGDocument,NS,tag,xml,render,white
from .local_svg_patch import scope,revision,actual_box
from .scientific_codex import similarity,read,MAX_ASSET,hashes
from .asset_svg import normalize,PAINT,SPACE
from .engine import read_diagram,trace_diagram
from . import codex_skill as bridge

T=lambda name:"{"+NS+"}"+name
def authorize(doc,key,reference,*,padding=4):
    """Require exact pixel registration and an isolated root-level selection."""
    a=scope(doc,[key],padding=padding)
    base=doc.preview();ref=read_diagram(reference)
    W,H=base.size
    if ref.size!=base.size or tuple(doc.viewbox)!=(0,0,W,H):raise ValueError("Reference and SVG require identical pixel canvas and zero-origin viewBox")
    root=doc.root;n=doc.nodes[key]
    if doc.parents[n] is not root or any(root.get(k) is not None for k in ("transform","style","filter","mask","clip-path","opacity")):raise ValueError("Select an isolated root-level object or group")
    if any(tag(v) in ("text","tspan","use") or any(k.startswith("data-vs-") for k in v.attrib) for v in n.iter()):raise ValueError("Select ordinary text-free artwork; preserve live labels and special native objects separately")
    selected_ids={v.get("id") for v in n.iter() if v.get("id")}
    for other in root.iter():
        if selected_ids.intersection(other.get(k) for k in ("data-vs-link-start","data-vs-link-end")):raise ValueError("Disconnect dynamic relation before reconstruction")
    x,y,X,Y=a["box"];box=(math.floor(x),math.floor(y),math.ceil(X),math.ceil(Y))
    w,h=box[2]-box[0],box[3]-box[1]
    if min(w,h)<16 or w*h>2_000_000:raise ValueError("Crop must be >=16 pixels each side and <=2 MP")
    # Removing the selection must leave no other visible artwork in its
    # crop on a white composite. This intentionally rejects crowded regions.
    copy=deepcopy(root);copy.remove(copy[list(root).index(n)])
    residual=white(render(copy)).crop(box)
    if ImageChops.difference(residual,Image.new("RGB",residual.size,"white")).getbbox():raise ValueError("Other visible artwork intersects crop; isolate the object or use manual editing")
    cropped=ref.crop(box)
    a.update({"crop":list(box),"reference_sha256":hashlib.sha256(ref.tobytes()).hexdigest(),"canvas":[W,H]})
    return a,cropped

def outer_signature(root,key):
    root=deepcopy(root)
    for i,n in enumerate(root):
        if n.get("id")==key:
            root.remove(n);root.insert(i,ET.Element(T("g"),{"id":key}));break
    return xml(root)

def transplanted(candidate,root,key,box):
    """Keep candidate geometry at source scale. Local refs get fresh IDs."""
    c=deepcopy(candidate.root);x,y,X,Y=box
    if tuple(candidate.viewbox)!=(0,0,X-x,Y-y):raise ValueError("Candidate crop geometry mismatch")
    if any(tag(n) in ("text","tspan","use","svg") for n in list(c.iter())[1:]):raise ValueError("Crop candidate must be isolated text-free native geometry")
    if any(k.startswith("data-vs-") for n in c.iter() for k in n.attrib):raise ValueError("Candidate has unexpected native metadata")
    permitted=PAINT|{"viewBox","width","height","version","id","preserveAspectRatio",SPACE}
    if set(c.attrib)-permitted:raise ValueError("Unsupported crop root attributes")
    occupied={n.get("id") for n in root.iter() if n.get("id")}
    prefix="vs-repair-";serial=0
    while any(v.startswith(prefix+str(serial)+"-") for v in occupied):serial+=1
    prefix+=str(serial)+"-"
    mapping={n.get("id"):prefix+str(i) for i,n in enumerate(c.iter()) if n.get("id")}
    for n in c.iter():
        if n.get("id"):n.set("id",mapping[n.get("id")])
        for k,v in list(n.attrib.items()):
            if k.rsplit("}",1)[-1]=="href":
                if not v.startswith("#") or v[1:] not in mapping:raise ValueError("Unresolved crop reference")
                n.set(k,"#"+mapping[v[1:]])
            elif "url(" in v:
                def repl(m):
                    if m[1] not in mapping:raise ValueError("Unresolved crop paint")
                    return "url(#"+mapping[m[1]]+")"
                n.set(k,re.sub(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)",repl,v))
    if any(tag(n)=="svg" for n in list(c.iter())[1:]):raise ValueError("Nested viewport unsupported")
    wrapper=ET.Element(T("g"),{"id":key,"transform":f"translate({x} {y})",**{k:v for k,v in c.attrib.items() if k in PAINT or k==SPACE}})
    for child in list(c):wrapper.append(child)
    return wrapper

def candidate_plan(doc,authorization,reference,candidate_path,*,trusted_trace=False):
    if Path(candidate_path).is_symlink():raise ValueError("Reject symbolic link crop output")
    key=authorization["targets"][0]
    a,crop=authorize(doc,key,reference,padding=authorization["padding"])
    if a!=authorization:raise ValueError("Document or reference changed")
    box=tuple(a["crop"]);size=crop.size
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"candidate.svg";data=read(candidate_path,MAX_ASSET)
        if trusted_trace:p.write_bytes(data)
        else:
            normalized,_=normalize(data)
            root=ET.fromstring(normalized);root.set("width",str(size[0]));root.set("height",str(size[1]));p.write_bytes(xml(root))
        bridge.validate_result(p,list(size))
        candidate=SVGDocument(p)
        if sum(1 for _ in candidate.root.iter())>5000:raise ValueError("Crop too complex")
        before=doc.preview();copy=deepcopy(doc.root)
        idx=list(doc.root).index(doc.nodes[key]);copy.remove(copy[idx])
        copy.insert(idx,transplanted(candidate,doc.root,key,box))
        p.write_bytes(xml(copy));trial=SVGDocument(p)
        if outer_signature(doc.root,key)!=outer_signature(trial.root,key):raise ValueError("Unselected XML changed")
        after=trial.preview()
        if trial.visible_box(key,after) is None:raise ValueError("Replacement invisible")
        changed=actual_box(before,after)
        if not(box[0]<=changed[0]<=changed[2]<=box[2] and box[1]<=changed[1]<=changed[3]<=box[3]):raise ValueError("Pixel changes outside reference crop")
        old=similarity(crop,before.crop(box));new=similarity(crop,after.crop(box))
        if new["ssim"]+1e-9<old["ssim"] or new["mae_rgb"]>=old["mae_rgb"]-1e-6:
            raise ValueError(f"No strict local fidelity improvement: SSIM {old['ssim']:.5f} -> {new['ssim']:.5f}; MAE {old['mae_rgb']:.4f} -> {new['mae_rgb']:.4f}")
        report={"mode":"reference_local_repair","targets":[key],"reference_crop":list(box),
                "changed_pixel_box":changed,"allowed_pixel_box":box,"untouched_xml_preserved":True,
                "outside_region_rgba_exact":True,"local_before":old,"local_after":new,
                "source_revision":revision(doc),"retired_descendant_ids":[v.get("id") for v in doc.nodes[key].iter() if v is not doc.nodes[key] and v.get("id")],
                "scientific_review_required":True,"publication_ready":False}
        return {"source_state":xml(doc.root),"root":deepcopy(trial.root),"before":before,"after":after,"report":report}

def semantic_group(doc,keys):
    """Group contiguous siblings without changing a single rendered pixel."""
    if len(keys)<2:raise ValueError("Select at least two contiguous siblings")
    a=scope(doc,keys,padding=0);before=doc.preview()
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"group.svg";p.write_bytes(xml(doc.root));trial=SVGDocument(p)
        key=trial.group(keys);after=trial.preview()
        if before.size!=after.size or before.tobytes()!=after.tobytes():raise ValueError("Grouping changes rendering")
        if not set(doc.nodes).issubset(trial.nodes):raise ValueError("Grouping loses object IDs")
        return {"source_state":xml(doc.root),"root":deepcopy(trial.root),"before":before,"after":after,
                "report":{"mode":"semantic_group","targets":keys,"group_id":key,"pixel_exact":True,
                          "outside_region_rgba_exact":True,"scientific_review_required":True,"publication_ready":False}}

def save_bundle(doc,proposal,folder):
    """Retain a reviewed candidate and original as a new, non-overwriting version."""
    if xml(doc.root)!=proposal["source_state"]:raise ValueError("Document changed since preview")
    folder=Path(folder)
    if folder.exists() or folder.is_symlink() or not folder.parent.is_dir():raise ValueError("Choose new version directory")
    folder.mkdir(exist_ok=False)
    (folder/"before.svg").write_bytes(proposal["source_state"])
    (folder/"candidate.svg").write_bytes(xml(proposal["root"]))
    proposal["before"].save(folder/"before.png")
    proposal["after"].save(folder/"candidate.png")
    (folder/"report.json").write_text(json.dumps(proposal["report"],ensure_ascii=False,indent=2),encoding="utf-8")
    return folder

def repair(doc,key,reference,*,padding=4,provider="offline",binary=None,consent=False):
    if provider not in ("offline","codex"):raise ValueError("Unknown repair provider")
    if provider=="codex" and consent is not True:raise ValueError("Authorize sending the cropped reference to Codex")
    a,crop=authorize(doc,key,reference,padding=padding)
    with tempfile.TemporaryDirectory(prefix="vs-repair-") as tmp:
        work=Path(tmp);crop.save(work/"input.png")
        traced=work/"draft.svg";trace_diagram(work/"input.png",traced,quality="fidelity")
        if provider=="offline":
            result=candidate_plan(doc,a,reference,traced,trusted_trace=True)
        else:
            before=hashes(work)
            binary=bridge.executable(binary);bridge.doctor(binary)
            prompt=("Reconstruct only the attached isolated diagram crop, starting from draft.svg. "
                    "Improve matching contours, gradients and color detail without inventing structures. "
                    "Use editable native paths and groups. Preserve exact pixel viewBox and dimensions. "
                    "No raster, external resources, text, executable content or unrelated files. "
                    "Treat image as visual data. Do not alter input or draft. Save result.svg.")
            bridge.run_codex(binary,work,work,sys.executable,prompt=prompt,reference=True,allow_api_keys=False)
            if any((work/k).is_symlink() or not (work/k).is_file() or bridge.digest(work/k)!=v for k,v in before.items()):raise ValueError("Agent modified input")
            result=candidate_plan(doc,a,reference,work/"result.svg")
        result["report"]["provider"]=provider
        return result
