"""Conservative composition quality diagnostics, not publication certification.

Text extents are estimates (not font shaping). Edge crossings are measured
on route polylines, not arrowheads. Scientific interpretation remains reviewed.
"""
import math,unicodedata
from itertools import combinations
from .svg_document import tag,matrix,multiply
from .ai_layout import overlap,intersects_segment

def text_box(doc,key):
    node=doc.nodes[key]
    if tag(node)!="text" or len(node):raise ValueError("Unsupported text geometry")
    text=node.text or "";size=float(node.get("font-size","16"))
    width=size*sum(1.05 if unicodedata.east_asian_width(c) in ("W","F") else .64 for c in text)
    x=float(node.get("x","0"));y=float(node.get("y","0"))
    anchor=node.get("text-anchor","start")
    if anchor=="middle":x-=width/2
    elif anchor=="end":x-=width
    elif anchor!="start":raise ValueError("Unsupported text anchor")
    a,b,c,d,e,f=multiply(doc.parent_matrix(key),matrix(node.get("transform")))
    corners=[(a*u+c*v+e,b*u+d*v+f) for u in (x,x+width) for v in (y-size,y+size*.25)]
    return (min(p[0] for p in corners),min(p[1] for p in corners),max(p[0] for p in corners),max(p[1] for p in corners)),size*min(math.hypot(a,b),math.hypot(c,d))

def crossing(a,b,c,d):
    # Orthogonal interior crossing; collinear overlaps measured separately.
    if a[0]==b[0] and c[1]==d[1]:a,b,c,d=c,d,a,b
    if a[1]==b[1] and c[0]==d[0]:
        return min(a[0],b[0])+1e-6<c[0]<max(a[0],b[0])-1e-6 and min(c[1],d[1])+1e-6<a[1]<max(c[1],d[1])-1e-6
    return False
def shared(a,b,c,d):
    if a[0]==b[0]==c[0]==d[0]:
        return min(max(a[1],b[1]),max(c[1],d[1]))-max(min(a[1],b[1]),min(c[1],d[1]))>1
    if a[1]==b[1]==c[1]==d[1]:
        return min(max(a[0],b[0]),max(c[0],d[0]))-max(min(a[0],b[0]),min(c[0],d[0]))>1
    return False
def audit(spec,doc,report,*,print_width_mm=180,min_font_pt=6):
    if not 40<=print_width_mm<=500 or not 3<=min_font_pt<=20:raise ValueError("Invalid print dimensions")
    scene=spec["scene"];W,H=spec["canvas"]
    issues=[];texts={};font_pt={}
    factor=print_width_mm*72/25.4/W
    for k,n in doc.nodes.items():
        if tag(n)!="text":continue
        try:
            box,size=text_box(doc,k);texts[k]=box;font_pt[k]=size*factor
            if size*factor<min_font_pt:issues.append({"code":"small_print_text","object":k,"points":round(size*factor,2)})
            if box[0]<0 or box[1]<0 or box[2]>W or box[3]>H:issues.append({"code":"text_outside_canvas","object":k})
        except (ValueError,TypeError,KeyError):issues.append({"code":"text_geometry_unknown","object":k})
    for (k,a),(j,b) in combinations(texts.items(),2):
        if overlap(a,b):issues.append({"code":"text_collision_estimate","objects":[k,j]})
    edges={e["edge"]:e for e in report["edges"]}
    for e in scene["edges"]:
        item=edges.get(e["id"],{})
        if not item.get("routed") or item.get("object") not in doc.nodes:
            issues.append({"code":"missing_relation","edge":e["id"]});continue
        if e["label"] and item.get("label") not in doc.nodes:issues.append({"code":"missing_relation_label","edge":e["id"]})
        for k,box in texts.items():
            if any(intersects_segment(a,b,box) for a,b in zip(item["points"],item["points"][1:])):
                issues.append({"code":"edge_text_collision_estimate","edge":e["id"],"object":k})
    routes=[e for e in edges.values() if e.get("routed")]
    for a,b in combinations(routes,2):
        sa=list(zip(a["points"],a["points"][1:]));sb=list(zip(b["points"],b["points"][1:]))
        if any(crossing(u,v,x,y) for u,v in sa for x,y in sb):issues.append({"code":"edge_crossing","edges":[a["edge"],b["edge"]]})
        if any(shared(u,v,x,y) for u,v in sa for x,y in sb):issues.append({"code":"edge_shared_segment","edges":[a["edge"],b["edge"]]})
    for n in scene["nodes"]:
        if report["nodes"].get(n["id"]) not in doc.nodes:issues.append({"code":"missing_node","node":n["id"]})
    for w in report["warnings"]:
        if w["code"] in ("node_overlap","region_overlap"):issues.append(w)
    counts={}
    for i in issues:counts[i["code"]]=counts.get(i["code"],0)+1
    critical=sum(counts.get(k,0) for k in ("missing_relation","missing_relation_label","missing_node","node_overlap","region_overlap"))
    collisions=sum(counts.get(k,0) for k in ("edge_crossing","edge_shared_segment","edge_text_collision_estimate","text_collision_estimate","text_outside_canvas"))
    typography=counts.get("small_print_text",0)+counts.get("text_geometry_unknown",0)
    return {"issues":issues,"counts":counts,"quality_rank":[critical,collisions,typography],
            "print_width_mm":print_width_mm,"min_font_pt":min_font_pt,"minimum_estimated_pt":round(min(font_pt.values(),default=0),2),
            "text_measurement":"estimated transformed text extents; not exact glyph shaping","publication_ready":False}
