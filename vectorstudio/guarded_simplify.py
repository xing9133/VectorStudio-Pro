"""Bounded polygon simplification preserving ring count and signed area.

Not a topology proof or semantic simplifier. The document layer applies a
render-difference gate and requires explicit user review.
"""
from math import isfinite
from .spatial_paths import polygons,ALLOWED
import re

def area(p):
    return .5*sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(p,p[1:]+p[:1]))

def rdp(p,tol):
    keep={0,len(p)-1};todo=[(0,len(p)-1)]
    while todo:
        i,j=todo.pop();a,b=p[i],p[j];dx,dy=b[0]-a[0],b[1]-a[1];q=dx*dx+dy*dy
        best=tol*tol;idx=None
        for k in range(i+1,j):
            x,y=p[k][0]-a[0],p[k][1]-a[1]
            t=max(0,min(1,(x*dx+y*dy)/q)) if q else 0
            d=(x-t*dx)**2+(y-t*dy)**2
            if d>best:best=d;idx=k
        if idx is not None:keep.add(idx);todo.extend(((i,idx),(idx,j)))
    return sorted(keep)

def simplify(root,tolerance=.5,keys=None):
    if not isfinite(tolerance) or not 0<tolerance<=.5:raise ValueError("Tolerance must be 0–0.5 SVG units")
    if root.get("transform") or root.get("style") or root.get("data-vs-locked")=="1":raise ValueError("Unsupported root")
    allowed=set(keys) if keys is not None else None
    refs=set()
    for el in root.iter():
        for k,v in el.attrib.items():
            if k!="id":refs.update(re.findall(r"#([\w.-]+)",v))
    report={"paths_changed":0,"nodes_before":0,"nodes_after":0,"removed_nodes":0,"tolerance":tolerance}
    for node in root:
        if not node.tag.endswith("}path") or (allowed is not None and node.get("id") not in allowed):continue
        if (node.get("id") in refs or set(node.attrib)-ALLOWED or node.get("stroke","none")!="none" or node.get("data-vs-locked")=="1" or len(node) or not re.fullmatch(r"#[0-9a-fA-F]{6}",node.get("fill","")) or node.get("fill-opacity","1") not in ("1","1.0") or node.get("opacity","1") not in ("1","1.0")):continue
        parts=polygons(node.get("d",""))
        if not parts:continue
        output=[];before=after=0
        for data,_ in parts:
            tokens=data.split();pairs=[(tokens[i+1],tokens[i+2]) for i in range(0,len(tokens)-1,3)]
            before+=len(pairs);p=[tuple(map(float,v)) for v in pairs];clean=pairs
            # Tiny rings and short polygons stay untouched.
            if 8<=len(p)<=5000:
                orig=area(p)
                if abs(orig)>=4:
                    j=max(range(1,len(p)),key=lambda i:(p[i][0]-p[0][0])**2+(p[i][1]-p[0][1])**2)
                    ix=rdp(p[:j+1],tolerance)+[j+i for i in rdp(p[j:]+[p[0]],tolerance)[1:-1]]
                    q=[p[i] for i in ix];new=area(q)
                    if len(q)>=4 and orig*new>0 and abs(new-orig)<=.025*abs(orig):clean=[pairs[i] for i in ix]
            after+=len(clean);output.append("M "+" L ".join(" ".join(v) for v in clean)+" Z")
        report["nodes_before"]+=before;report["nodes_after"]+=after
        if after<before:node.set("d"," ".join(output));report["paths_changed"]+=1
    report["removed_nodes"]=report["nodes_before"]-report["nodes_after"]
    return report
