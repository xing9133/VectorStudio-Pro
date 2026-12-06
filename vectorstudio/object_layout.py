"""Atomic alignment and equal-gap distribution of selected native root objects."""
import math,re
from copy import deepcopy
from .svg_document import render,matrix,multiply,xml,tag,DEFS
MODES=("left","hcenter","right","top","vcenter","bottom","distribute_x","distribute_y")
LABELS=("左对齐","水平居中对齐","右对齐","顶端对齐","垂直居中对齐","底端对齐","水平等间距","垂直等间距")
URL=re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)")

def boxes(document,keys):
    root=document.root
    if any(root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
        raise ValueError("Unsupported transformed or clipped canvas")
    if root.get("data-vs-locked")=="1":raise ValueError("Canvas is locked")
    if len(keys)>24:raise ValueError("Select at most 24 root-level objects")
    base=document.preview()
    if base.width*base.height*(len(keys)+1)>96_000_000:raise ValueError("Layout exceeds render budget; select fewer objects")
    vx,vy,w,h=document.viewbox
    selection=[]
    selected_nodes={document.nodes[key] for key in keys}
    for key in keys:
        document.require_editable(key);node=document.nodes[key]
        if document.parents.get(node) is not root:raise ValueError("Select independent root-level objects/groups")
        if node.get("display")=="none" or node.get("visibility")=="hidden" or node.get("data-vs-replaced-original"):
            raise ValueError("Hidden object cannot be aligned")
        if any(n.get("data-vs-object-set") for n in node.iter()):
            raise ValueError("Resolve named logical sets before independent alignment")
        # Refuse external references to a moving object's contents. Local
        # paint refs and defs within the selected group remain intact.
        descendants=set(node.iter());ids={n.get("id") for n in descendants if n.get("id")}
        for other in root.iter():
            if other in descendants:continue
            for k,v in other.attrib.items():
                if (k.rsplit("}",1)[-1]=="href" and v.startswith("#") and v[1:] in ids) or ids.intersection(URL.findall(v)):
                    raise ValueError("Other objects reference selected geometry or definitions")
        copy=deepcopy(root);index=list(root).index(node)
        for i,child in reversed(list(enumerate(copy))):
            if i!=index and tag(child) not in DEFS:copy.remove(child)
        im=render(copy)
        if im.size!=base.size:raise ValueError("Isolated rendering changed canvas")
        b=im.getchannel("A").getbbox()
        if b is None or b[0]==0 or b[1]==0 or b[2]==im.width or b[3]==im.height:
            raise ValueError("Invisible or possibly clipped object; move it inside canvas first")
        selection.append((key,(vx+b[0]*w/im.width,vy+b[1]*h/im.height,vx+b[2]*w/im.width,vy+b[3]*h/im.height)))
    return selection

def offsets(items,mode):
    if mode not in MODES:raise ValueError("Unknown layout operation")
    if len(items)<(3 if mode.startswith("distribute") else 2):
        raise ValueError("Select at least three objects for distribution or two for alignment")
    x=min(b[0] for _,b in items);y=min(b[1] for _,b in items)
    X=max(b[2] for _,b in items);Y=max(b[3] for _,b in items)
    if mode=="left":return [(k,x-b[0],0.) for k,b in items]
    if mode=="right":return [(k,X-b[2],0.) for k,b in items]
    if mode=="hcenter":return [(k,(x+X-b[0]-b[2])/2,0.) for k,b in items]
    if mode=="top":return [(k,0.,y-b[1]) for k,b in items]
    if mode=="bottom":return [(k,0.,Y-b[3]) for k,b in items]
    if mode=="vcenter":return [(k,0.,(y+Y-b[1]-b[3])/2) for k,b in items]
    axis=0 if mode=="distribute_x" else 1
    ordered=sorted(items,key=lambda pair:(pair[1][axis]+pair[1][axis+2],pair[0]))
    lo=ordered[0][1][axis];hi=ordered[-1][1][axis+2]
    total=sum(b[axis+2]-b[axis] for _,b in ordered)
    gap=(hi-lo-total)/(len(ordered)-1)
    if gap<0:raise ValueError("Not enough space for nonoverlapping equal gaps")
    cursor=lo;result=[]
    for key,b in ordered:
        delta=cursor-b[axis];result.append((key,delta,0.) if axis==0 else (key,0.,delta))
        cursor+=b[axis+2]-b[axis]+gap
    return result

def apply(document,keys,mode):
    keys=list(dict.fromkeys(keys))
    if mode not in MODES or len(keys)<(3 if mode.startswith("distribute") else 2):raise ValueError("Select two or three independent objects")
    items=boxes(document,keys)
    moves=offsets(items,mode);edits=[]
    for key,dx,dy in moves:
        node=document.nodes[key]
        m=multiply((1,0,0,1,dx,dy),matrix(node.get("transform")))
        if not all(math.isfinite(v) and abs(v)<1e9 for v in m):raise ValueError("Invalid layout transform")
        if abs(dx)+abs(dy)>1e-10:edits.append((node,"matrix("+" ".join(f"{v:.10g}" for v in m)+")"))
    def action():
        for node,value in edits:node.set("transform",value)
    document.change(action)
    return moves
