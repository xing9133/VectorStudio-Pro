"""Explicit polygon cutting of selected flat SVG shapes with exact render gates.

A cut is a geometric partition, not a semantic object detector. Never erase
or rasterize a shape. Reject antialias seams and unsupported paint.
"""
import math
import re
from copy import deepcopy
from xml.etree import ElementTree as ET
import pathops
from .gradient_rebuild import shape
from .svg_document import NS,render

S="{"+NS+"}"

def polygon(points,size):
    points=[tuple(p) for p in points]
    W,H=size
    if not 3<=len(points)<=128 or len(set(points))!=len(points):
        raise ValueError("Use 3–128 distinct polygon vertices")
    if any(len(p)!=2 or not all(math.isfinite(v) for v in p) or not 0<=p[0]<=W or not 0<=p[1]<=H for p in points):
        raise ValueError("Invalid polygon coordinates")
    def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def intersect(a,b,c,d):
        if max(a[0],b[0])<min(c[0],d[0]) or max(c[0],d[0])<min(a[0],b[0]) or max(a[1],b[1])<min(c[1],d[1]) or max(c[1],d[1])<min(a[1],b[1]):return False
        return cross(a,b,c)*cross(a,b,d)<=0 and cross(c,d,a)*cross(c,d,b)<=0
    n=len(points)
    for i in range(n):
        for j in range(i+2,n):
            if i==0 and j==n-1:continue
            if intersect(points[i],points[(i+1)%n],points[j],points[(j+1)%n]):
                raise ValueError("Self-intersecting polygon")
    area=abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(points,points[1:]+points[:1])))/2
    if area<16 or area>1_000_000:raise ValueError("Polygon area outside 16–1000000 pixels")
    path=pathops.Path()
    path.moveTo(*points[0])
    for p in points[1:]:path.lineTo(*p)
    path.close()
    return path

def path_data(path):
    data=[];vertices=0
    for verb,pts in path:
        if verb==pathops.PathVerb.CLOSE:data.append("Z");continue
        if verb not in {pathops.PathVerb.MOVE,pathops.PathVerb.LINE}:raise ValueError("Unexpected curved cut")
        data.append(("M" if verb==pathops.PathVerb.MOVE else "L")+" "+" ".join(format(v,".9g") for v in pts[0]))
        vertices+=1
    return " ".join(data),vertices

def partition(root,nodes,points,size):
    if not 1<=len(nodes)<=16:raise ValueError("Select 1–16 flat shapes to cut")
    if any(root.get(k) is not None for k in ("transform","style","stroke","stroke-width","filter","mask","clip-path","opacity","display","visibility")) or root.get("data-vs-locked")=="1":
        raise ValueError("Unsupported root presentation")
    W,H=size
    mask=polygon(points,size)
    used={n.get("id") for n in root.iter()}
    refs=set()
    for n in root.iter():
        for k,v in n.attrib.items():
            if k!="id":refs.update(re.findall(r"#([\w.-]+)",v))
    result={"cut":[],"inside_ids":[],"skipped":[],"isolated_pixels_exact":True,"human_review_required":True}
    serial=0;budget=0
    for node in nodes:
        key=node.get("id")
        try:
            if key in refs:raise ValueError("Referenced shape")
            p,count=shape(node)
            budget+=count
            if budget>80000:raise ValueError("Selected vertex budget exceeded")
            l,t,r,b=p.bounds
            if not(0<=l<r<=W and 0<=t<b<=H):raise ValueError("Shape outside supported canvas")
            x,y=max(0,math.floor(l)-2),max(0,math.floor(t)-2)
            X,Y=min(W,math.ceil(r)+2),min(H,math.ceil(b)+2)
            if (X-x)*(Y-y)>1_000_000:raise ValueError("Shape exceeds local render budget")
            inner=pathops.op(p,mask,pathops.PathOp.INTERSECTION)
            outer=pathops.op(p,mask,pathops.PathOp.DIFFERENCE)
            di,ni=path_data(inner);do,no=path_data(outer)
            if not ni or not no:raise ValueError("Shape does not cross the polygon")
            if ni+no>count+4000:raise ValueError("Cut adds too many vertices")
            attrs={k:v for k,v in node.attrib.items() if k not in {"id","d","x","y","width","height","fill-rule"}}
            while True:
                serial+=1;new=f"vs-cut-{serial}"
                if new not in used:used.add(new);break
            def piece(path,data,id):
                rule="evenodd" if path.fillType==pathops.FillType.EVEN_ODD else "nonzero"
                return ET.Element(S+"path",{**attrs,"id":id,"d":data,"fill-rule":rule})
            outside=piece(outer,do,key);inside=piece(inner,di,new)
            isolated=ET.Element(root.tag,{**root.attrib,"width":str(X-x),"height":str(Y-y),"viewBox":f"{x} {y} {X-x} {Y-y}"})
            isolated.append(deepcopy(node))
            before=render(isolated)
            isolated.remove(isolated[0]);isolated.extend([deepcopy(outside),deepcopy(inside)])
            after=render(isolated)
            if before.size!=after.size or before.tobytes()!=after.tobytes():
                raise ValueError("Cut introduces an antialias seam or changes isolated pixels")
            index=list(root).index(node);root.remove(node);root.insert(index,outside);root.insert(index+1,inside)
            result["cut"].append({"original":key,"inside":new,"vertices_before":count,"vertices_after":ni+no})
            result["inside_ids"].append(new)
        except (ValueError,TypeError,RuntimeError,pathops.PathOpsError) as exc:
            result["skipped"].append({"id":key,"reason":str(exc)[:200]})
    return result
