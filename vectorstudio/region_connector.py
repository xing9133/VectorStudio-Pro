"""Conservative straight connector fit in a user-selected source rectangle.
No inferred biological relationships. User must review kind and direction.
Uniform background only; complex arrows stay in region-first trace mode.
"""
import numpy as np
from scipy.ndimage import label
from .svg_document import white,render,NS
from xml.etree import ElementTree as ET
from .manual_connector import attributes

def suggest_connector(image,box):
    if len(box)!=4 or any(type(v) is not int for v in box):raise ValueError("Select integer source coordinates")
    x,y,X,Y=box
    if not (0<=x<X<=image.width and 0<=y<Y<=image.height and min(X-x,Y-y)>=6 and (X-x)*(Y-y)<=250000):
        raise ValueError("Select a small connector region")
    a=np.asarray(white(image.crop(box)),dtype=np.float64)
    border=np.concatenate((a[0],a[-1],a[1:-1,0],a[1:-1,-1]))
    bg=np.median(border,axis=0)
    if np.mean(np.max(np.abs(border-bg),axis=1)<=12)<.90:
        raise ValueError("Nonuniform or crowded border; use manual connector or local trace")
    distance=np.max(np.abs(a-bg),axis=2)
    peak=float(np.percentile(distance[distance>12],90)) if (distance>12).any() else 0
    if peak<30:raise ValueError("Insufficient foreground contrast")
    mask=distance>=max(20,peak*.45)
    components,n=label(mask,structure=np.ones((3,3),int))
    counts=np.bincount(components.ravel());counts[0]=0
    if n==0 or counts.max()<16:raise ValueError("No sufficient connector foreground")
    main=components==counts.argmax()
    if main.sum()/mask.sum()<.93 or main[0].any() or main[-1].any() or main[:,0].any() or main[:,-1].any():
        raise ValueError("Multiple objects or cropped connector; isolate with margin")
    yy,xx=np.where(main)
    pts=np.column_stack((xx+.5,yy+.5))
    center=pts.mean(axis=0);_,vectors=np.linalg.eigh(np.cov(pts-center,rowvar=False))
    axis=vectors[:,-1]
    if axis[0]<0 or (abs(axis[0])<1e-8 and axis[1]<0):axis=-axis
    normal=np.array([-axis[1],axis[0]])
    t=(pts-center)@axis;v=(pts-center)@normal
    lo,hi=float(t.min()),float(t.max());length=hi-lo
    mid=(t>lo+.32*length)&(t<lo+.68*length)
    if mid.sum()<8:raise ValueError("Cannot estimate connector shaft")
    shaft=float(mid.sum()/(.36*length))
    if length<max(10,shaft*4):raise ValueError("Not a sufficiently elongated straight connector")
    midv=float(np.median(v[mid]))
    # Compare end spreads, not just dark-pixel count. Reject ambiguity rather
    # than infer a biochemical activation or inhibition sign.
    left=t<lo+.28*length;right=t>hi-.28*length
    def spread(sel):return float(np.percentile(v[sel],95)-np.percentile(v[sel],5)+1)
    L,R=spread(left),spread(right)
    if min(L,R)>shaft*2.1 or np.percentile(np.abs(v[mid]-midv),95)>shaft:
        raise ValueError("Bent, double-headed or complex connector; use manual reconstruction")
    flipped=L>R
    if flipped:lo,hi=hi,lo
    broad=max(L,R);kind="arrow" if broad>max(shaft*1.7,shaft+2) else "line"
    head=min(length*.32,max(3.,broad/.9)) if kind=="arrow" else 3.
    width=max(.25,min(40.,shaft))
    # Account for rounded SVG line caps; endpoints in source coordinates.
    sign=1 if hi>lo else -1
    start=center+axis*(lo+sign*width/2)+normal*midv
    end=center+axis*(hi-sign*width/2)+normal*midv
    ink=np.median(a[main & (distance>=peak*.8)],axis=0)
    if not np.isfinite(ink).all():raise ValueError("Cannot estimate ink color")
    color="#"+''.join(f"{int(round(c)):02x}" for c in ink)
    info={"start":tuple(round(float(c),3) for c in start+np.array([x,y])),
          "end":tuple(round(float(c),3) for c in end+np.array([x,y])),
          "kind":kind,"color":color,"width":round(width,3),"head":round(head,3)}
    attributes(**info)
    if kind=="arrow":
        # Compare actual rendered footprints. Users still review direction.
        def score(q):
            root=ET.Element("{"+NS+"}svg",{"width":str(X-x),"height":str(Y-y),"viewBox":f"{x} {y} {X-x} {Y-y}"})
            ET.SubElement(root,"{"+NS+"}path",attributes(**q))
            predicted=np.asarray(render(root))[:,:,3]>=128
            return float((predicted&main).sum()/max(1,(predicted|main).sum()))
        baseline=score(info);best=info;best_score=baseline
        for factor in (.65,.85,1.,1.2,1.5):
            q=dict(info,kind="filled_arrow",head=round(max(3.,min(length*.4,head*factor)),3))
            q["start"]=tuple(round(float(c),3) for c in center+axis*lo+normal*midv+np.array([x,y]))
            q["end"]=tuple(round(float(c),3) for c in center+axis*hi+normal*midv+np.array([x,y]))
            try:quality=score(q)
            except ValueError:continue
            if quality>best_score:best,best_score=q,quality
        if best_score>=baseline+.08 and best_score>=.68:info=best
    return info
