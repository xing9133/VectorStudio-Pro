"""Bounded, revision-bound edits to existing SVGs. No arbitrary model SVG/code.

Protect untouched XML, shared definitions and pixels outside an approved box.
Operations reuse native editor validation and undo history.
"""
import hashlib,json,math,re,tempfile
from pathlib import Path
from copy import deepcopy
from PIL import ImageChops
from .svg_document import SVGDocument,tag,xml
from .ai_scene import obj,number,sequence

MAX=2*1024*1024
STYLE={"fill","stroke","stroke_width","font_size","font_family","font_weight","font_style"}
def revision(doc):return hashlib.sha256(xml(doc.root)).hexdigest()
def parse(raw):
    if not isinstance(raw,(str,bytes)) or len(raw)>65536:raise ValueError("Patch exceeds limit")
    def unique(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError("Duplicate patch field")
            result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("Invalid number")))

def scope(doc,keys,*,padding=12,labels=None):
    if not isinstance(keys,list) or not 1<=len(keys)<=12 or any(not isinstance(k,str) for k in keys) or len(keys)!=len(set(keys)):raise ValueError("Select 1–12 distinct objects")
    padding=number(padding,0,80)
    base=doc.preview()
    selected=set()
    for k in keys:
        doc.require_editable(k);selected.add(doc.nodes[k])
    for n in selected:
        parent=doc.parents.get(n)
        while parent is not None:
            if parent in selected:raise ValueError("Select parent or child, not both")
            parent=doc.parents.get(parent)
    # Editing a referenced object can change other instances even if their
    # XML stays identical. Refuse cross-scope dependencies before proposing.
    subtree={n for root in selected for n in root.iter()}
    ids={n.get("id") for n in subtree if n.get("id")}
    for n in doc.root.iter():
        if n in subtree:continue
        for k,v in n.attrib.items():
            refs=re.findall(r"url\(\s*['\"]?#([^)'\"\s]+)",v)
            if k.rsplit("}",1)[-1]=="href" and v.startswith("#"):refs.append(v[1:])
            if ids.intersection(refs):raise ValueError("Unselected object references selected geometry")
    bounds=[doc.visible_box(k,base) for k in keys]
    if any(b is None for b in bounds):raise ValueError("Selection has no visible contribution")
    x,y,w,h=doc.viewbox
    box=[max(x,min(b[0] for b in bounds)-padding),max(y,min(b[1] for b in bounds)-padding),
         min(x+w,max(b[2] for b in bounds)+padding),min(y+h,max(b[3] for b in bounds)+padding)]
    if (box[2]-box[0])*(box[3]-box[1])>w*h*.65:raise ValueError("Select a smaller local region")
    permitted={}
    for k,value in (labels or {}).items():
        if k not in keys or tag(doc.nodes[k])!="text" or len(doc.nodes[k]) or not isinstance(value,str) or not value.strip() or len(value)>160 or any(ord(c)<32 for c in value):raise ValueError("Invalid explicit replacement label")
        permitted[k]=value
    return {"base_revision":revision(doc),"targets":keys,"box":box,"padding":padding,"approved_labels":permitted}

def masked(root,keys):
    root=deepcopy(root)
    for n in root.iter():
        if n.get("id") in keys:
            # Preserve location in painter order, hide only selected subtrees.
            key=n.get("id");n.clear();n.set("id",key)
    return xml(root)

def actual_box(before,after):
    if before.size!=after.size:raise ValueError("Canvas changed")
    boxes=[c.getbbox() for c in ImageChops.difference(before,after).split()]
    boxes=[b for b in boxes if b]
    if not boxes:raise ValueError("No visible change")
    return (min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))

def plan(doc,authorization,patch):
    # Authorization is made locally from a user selection, not model output.
    obj(authorization,("base_revision","targets","box","padding","approved_labels"))
    if authorization["base_revision"]!=revision(doc):raise ValueError("Original changed; reselect")
    fresh=scope(doc,authorization["targets"],padding=authorization["padding"],labels=authorization["approved_labels"])
    if fresh!=authorization:raise ValueError("Selection authorization changed")
    obj(patch,("base_revision","operations"))
    if patch["base_revision"]!=revision(doc):raise ValueError("Stale patch")
    keys=set(authorization["targets"])
    initial=xml(doc.root);before=doc.preview()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"draft.svg";path.write_bytes(initial);trial=SVGDocument(path)
        for op in sequence(patch["operations"],16,1):
            obj(op,("op","id","value"))
            k=op["id"]
            if not isinstance(k,str) or k not in keys:raise ValueError("Outside selected scope")
            value=op["value"]
            if op["op"]=="style":
                if not isinstance(value,dict) or not value or set(value)-STYLE:raise ValueError("Unsupported style edit")
                for field,v in value.items():
                    if field in {"stroke_width","font_size"}:number(v,.5,160)
                    elif not isinstance(v,str):raise ValueError("Invalid style value")
                trial.style(k,**value)
            elif op["op"]=="move":
                if not isinstance(value,list) or len(value)!=2:raise ValueError("Expected dx,dy")
                dx,dy=[number(x,-80,80) for x in value];trial.transform(k,dx=dx,dy=dy)
            elif op["op"]=="text":
                if k not in authorization["approved_labels"] or value!=authorization["approved_labels"][k]:raise ValueError("Text change not explicitly approved")
                trial.style(k,text=value)
            else:raise ValueError("Unsupported local edit")
        if masked(doc.root,keys)!=masked(trial.root,keys):raise ValueError("Unselected SVG or shared definition changed")
        after=trial.preview()
        if any(trial.visible_box(k,after) is None for k in keys):raise ValueError("Selected object became invisible")
        diff=actual_box(before,after)
        x,y,w,h=doc.viewbox;sx=before.width/w;sy=before.height/h
        a,b,c,d=authorization["box"]
        allowed=(max(0,math.floor((a-x)*sx)-1),max(0,math.floor((b-y)*sy)-1),min(before.width,math.ceil((c-x)*sx)+1),min(before.height,math.ceil((d-y)*sy)+1))
        if not (allowed[0]<=diff[0]<=diff[2]<=allowed[2] and allowed[1]<=diff[1]<=diff[3]<=allowed[3]):raise ValueError("Pixel change outside approved region")
        report={"base_revision":revision(doc),"changed_pixel_box":diff,"allowed_pixel_box":allowed,"untouched_xml_preserved":True,"outside_region_rgba_exact":True,"targets":authorization["targets"],"scientific_review_required":True,"publication_ready":False}
        return {"source_state":initial,"root":deepcopy(trial.root),"before":before,"after":after,"report":report}

def apply(doc,proposal,*,confirmed=False):
    if confirmed is not True:raise ValueError("Review and confirm candidate")
    if xml(doc.root)!=proposal["source_state"]:raise ValueError("Document changed since preview")
    doc.change(lambda:setattr(doc,"root",deepcopy(proposal["root"])))
    # Native change() creates one undo checkpoint.
    return proposal["report"]
