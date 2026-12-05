"""Bounded cubic approximation of closed polygon rings; not a topology proof."""
import re, math
import numpy as np
from .spatial_paths import polygons, ALLOWED

def fit_span(p,tol):
    p=np.asarray(p,dtype=float)
    length=np.linalg.norm(np.diff(p,axis=0),axis=1)
    if length.min()<=1e-9:return None
    t=np.r_[0,np.cumsum(length)]/length.sum()
    u=1-t
    A=np.column_stack((3*u*u*t,3*u*t*t))
    rhs=p-u[:,None]**3*p[0]-t[:,None]**3*p[-1]
    control=np.linalg.lstsq(A,rhs,rcond=None)[0]
    if not np.isfinite(control).all():return None
    if np.any(control<p.min(axis=0)-tol) or np.any(control>p.max(axis=0)+tol):return None
    # Compare to the piecewise linear span at five samples per original edge.
    fractions=np.linspace(0,1,5)
    tt=(t[:-1,None]+np.diff(t)[:,None]*fractions).ravel();uu=1-tt
    truth=(p[:-1,None,:]+np.diff(p,axis=0)[:,None,:]*fractions[None,:,None]).reshape(-1,2)
    fit=uu[:,None]**3*p[0]+(3*uu*uu*tt)[:,None]*control[0]+(3*uu*tt*tt)[:,None]*control[1]+tt[:,None]**3*p[-1]
    if np.linalg.norm(fit-truth,axis=1).max()>tol:return None
    return control,fit

def area(p):
    p=np.asarray(p);q=np.roll(p,-1,axis=0)
    return .5*float(np.sum(p[:,0]*q[:,1]-p[:,1]*q[:,0]))

def fit_ring(p,tol):
    n=len(p)
    if not 16<=n<=5000 or abs(area(p))<25:return None
    pts=np.asarray(p+[p[0]],dtype=float)
    commands=[];sample=[pts[0]];i=0;curves=0;cost=1
    fmt=lambda x:" ".join(f"{v:.6f}".rstrip("0").rstrip(".") or "0" for v in x)
    while i<n:
        accepted=False
        for count in (24,16,10,6):
            if i+count>n:continue
            result=fit_span(pts[i:i+count+1],tol)
            if result is None:continue
            c,points=result
            commands.append("C "+fmt(c[0])+" "+fmt(c[1])+" "+fmt(pts[i+count]))
            sample.extend(points[1:]);cost+=3;curves+=1;i+=count;accepted=True;break
        if not accepted:
            i+=1
            if i<n:commands.append("L "+fmt(pts[i]));cost+=1
            sample.append(pts[i])
    a,b=area(p),area(sample)
    if not curves or cost>=n or a*b<=0 or abs(a-b)>.01*abs(a):return None
    return "M "+fmt(pts[0])+" "+" ".join(commands)+" Z",cost,curves,len(commands)+1

def fit(root,tolerance=.6,keys=None):
    if not math.isfinite(tolerance) or not 0<tolerance<=.75:raise ValueError("Tolerance must be 0–0.75 SVG units")
    if any(root.get(k) is not None for k in ("transform","style","stroke","filter","clip-path","mask")) or root.get("data-vs-locked")=="1":raise ValueError("Unsupported root")
    allowed=set(keys) if keys is not None else None
    refs=set()
    for el in root.iter():
        for k,v in el.attrib.items():
            if k!="id":refs.update(re.findall(r"#([\w.-]+)",v))
    result={"paths_changed":0,"rings_fitted":0,"cubic_segments":0,"coordinate_pairs_before":0,"coordinate_pairs_after":0,"commands_before":0,"commands_after":0,"tolerance":tolerance}
    for node in root:
        if not node.tag.endswith("}path") or (allowed is not None and node.get("id") not in allowed):continue
        if (node.get("id") in refs or set(node.attrib)-ALLOWED or node.get("stroke","none")!="none" or node.get("data-vs-locked")=="1" or len(node) or not re.fullmatch(r"#[0-9a-fA-F]{6}",node.get("fill","")) or node.get("fill-opacity","1") not in ("1","1.0") or node.get("opacity","1") not in ("1","1.0")):continue
        parts=polygons(node.get("d",""))
        if not parts:continue
        changed=False;output=[]
        for data,_ in parts:
            tokens=data.split();p=[(float(tokens[i+1]),float(tokens[i+2])) for i in range(0,len(tokens)-1,3)]
            n=len(p);result["coordinate_pairs_before"]+=n;result["commands_before"]+=n
            fitted=fit_ring(p,tolerance)
            if fitted is None:
                output.append(data);result["coordinate_pairs_after"]+=n;result["commands_after"]+=n;continue
            path,cost,curves,commands=fitted
            output.append(path);result["coordinate_pairs_after"]+=cost;result["commands_after"]+=commands;result["cubic_segments"]+=curves;result["rings_fitted"]+=1;changed=True
        if changed:node.set("d"," ".join(output));result["paths_changed"]+=1
    return result
