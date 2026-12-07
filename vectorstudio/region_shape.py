"""Conservative flat-color geometric shape proposals."""
from xml.etree import ElementTree as ET
import numpy as np
from scipy.ndimage import label,binary_erosion
from .svg_document import NS,white,render

S="{"+NS+"}"
def suggest_shape(image,box):
    if len(box)!=4 or any(type(v) is not int for v in box):raise ValueError("Select integer source coordinates")
    x,y,X,Y=box
    if not (0<=x<X<=image.width and 0<=y<Y<=image.height and min(X-x,Y-y)>=8 and (X-x)*(Y-y)<=250000):
        raise ValueError("Select one small shape with background margin")
    a=np.asarray(white(image.crop(box)),dtype=float)
    border=np.concatenate((a[0],a[-1],a[1:-1,0],a[1:-1,-1]))
    bg=np.median(border,axis=0)
    if np.mean(np.max(np.abs(border-bg),axis=1)<=12)<.95:raise ValueError("Nonuniform background")
    dist=np.max(np.abs(a-bg),axis=2);strong=dist>20
    if strong.sum()<25:raise ValueError("No distinct foreground")
    peak=float(np.percentile(dist[strong],90));mask=dist>=max(20.,peak*.45)
    components,n=label(mask,structure=np.ones((3,3),int))
    counts=np.bincount(components.ravel());counts[0]=0
    if not n or counts.max()<25:raise ValueError("No sufficient foreground")
    main=components==counts.argmax()
    if main.sum()/mask.sum()<.98 or main[0].any() or main[-1].any() or main[:,0].any() or main[:,-1].any():raise ValueError("Multiple or clipped objects")
    yy,xx=np.where(main);l,t,r,b=int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)
    w,h=r-l,b-t
    if min(w,h)<5:raise ValueError("Shape too small")
    inner=binary_erosion(main,iterations=2)
    if inner.sum()<16:raise ValueError("No solid interior")
    rgb=np.median(a[inner],axis=0)
    if np.mean(np.max(np.abs(a[inner]-rgb),axis=1)<=16)<.96:raise ValueError("Shape contains multiple colors or a gradient")
    color="#"+''.join(f"{int(round(c)):02x}" for c in rgb)
    opts=[("rect",{"x":str(l+x),"y":str(t+y),"width":str(w),"height":str(h)})]
    cx=x+l+w/2;cy=y+t+h/2
    opts.append(("ellipse",{"cx":str(cx),"cy":str(cy),"rx":str(w/2),"ry":str(h/2)}))
    if abs(w-h)<=max(1,.04*max(w,h)):
        opts.append(("circle",{"cx":str(cx),"cy":str(cy),"r":str((w+h)/4)}))
    ranked=[]
    for kind,attrs in opts:
        attrs={**attrs,"fill":color}
        root=ET.Element(S+"svg",{"width":str(X-x),"height":str(Y-y),"viewBox":f"{x} {y} {X-x} {Y-y}"})
        ET.SubElement(root,S+kind,attrs)
        preview=render(root);m=np.asarray(preview)[:,:,3]>=128
        score=float((m&main).sum()/max(1,(m|main).sum()))
        ranked.append((score,kind,attrs,preview))
    ranked.sort(key=lambda q:(q[0],q[1]=="circle"),reverse=True)
    score,kind,attrs,preview=ranked[0]
    for q in ranked:
        if kind=="ellipse" and q[1]=="circle" and q[0]>=score-.005:score,kind,attrs,preview=q;break
    if score<.94:raise ValueError("No reliable simple shape fit; use local Cell64 trace")
    return {"kind":kind,"attrs":attrs,"preview":preview,"box":tuple(box),"mask_iou":score,"source_rgb":a.astype(np.uint8).tobytes()}

def insert_shape(doc,image,proposal,*,confirmed=False):
    if confirmed is not True:raise ValueError("Review shape first")
    if tuple(doc.viewbox)!=(0,0,*image.size):raise ValueError("Source and SVG coordinates differ")
    if doc.root.get("data-vs-locked")=="1" or any(doc.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
        raise ValueError("Unsupported or locked canvas root")
    q=suggest_shape(image,proposal["box"])
    if any(q[k]!=proposal[k] for k in ("kind","attrs","source_rgb")):raise ValueError("Source or proposal changed")
    occupied={n.get("id") for n in doc.root.iter()};i=1
    while f"vs-shape-{i}" in occupied:i+=1
    key=f"vs-shape-{i}"
    def action():ET.SubElement(doc.root,S+q["kind"],{"id":key,**q["attrs"]})
    doc.change(action);return key
