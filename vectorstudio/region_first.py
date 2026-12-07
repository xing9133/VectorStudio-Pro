"""Region-first reconstruction of an original raster illustration.
The trace is native vector; a native pixel-grid clip preserves the reviewed
silhouette. A rectangular crop alone is not semantic segmentation.
"""
import os
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import distance_transform_edt
from .cell_engine import trace_cell
from .svg_document import SVGDocument,NS,DEFS,OBJECTS,tag,xml,render,white
from ._free_svg.validate_vector_svg import audit_svg

S="{"+NS+"}"
MAX_PIXELS=1_000_000

def validate_box(image,box):
    if len(box)!=4 or any(type(v) is not int for v in box):raise ValueError("Use integer source pixel box")
    x,y,X,Y=box
    if not (0<=x<X<=image.width and 0<=y<Y<=image.height and min(X-x,Y-y)>=8 and (X-x)*(Y-y)<=MAX_PIXELS):
        raise ValueError("Select an 8x8 or larger region within 1 MP")
    return x,y,X,Y

def prepare_crop(image,box,*,points=None,mask=None):
    x,y,X,Y=validate_box(image,box);crop=image.crop(box).convert("RGBA")
    w,h=crop.size
    if points is not None and mask is not None:raise ValueError("Choose one reviewed mask")
    if points is not None:
        from .polygon_cut import polygon
        local=[(round(a-x),round(b-y)) for a,b in points]
        local=[p for i,p in enumerate(local) if not i or p!=local[i-1]]
        if len(local)>1 and local[0]==local[-1]:local.pop()
        polygon(local,(w,h))
        im=Image.new("1",(w,h));ImageDraw.Draw(im).polygon(local,fill=1)
        mask=np.array(im,dtype=bool)
    elif mask is None:mask=np.ones((h,w),bool)
    else:
        mask=np.asarray(mask)
        if mask.dtype!=np.bool_ or mask.shape!=(h,w):raise ValueError("Expected registered binary crop mask")
    rgba=np.asarray(crop);mask=mask&(rgba[:,:,3]>0)
    if mask.sum()<16:raise ValueError("Empty or too small foreground")
    # Cell's upstream precision backend flattens alpha on white. Fill the
    # excluded area with nearest visible foreground RGB, then clip native SVG.
    # This avoids injecting an artificial white border into palette tracing.
    original_rgb=np.asarray(white(crop));rgb=original_rgb.copy()
    if not mask.all():
        yy,xx=distance_transform_edt(~mask,return_distances=False,return_indices=True)
        rgb[~mask]=rgb[yy[~mask],xx[~mask]]
    target=np.zeros_like(rgba);target[mask,:3]=original_rgb[mask];target[mask,3]=255
    return Image.fromarray(rgb),Image.fromarray(target),mask,bool(((rgba[:,:,3]>0)&(rgba[:,:,3]<255)&mask).any())

def mask_path(mask):
    """Merge consecutive identical horizontal runs into native rectangles."""
    active={};rects=[]
    for y,row in enumerate(mask):
        edges=np.flatnonzero(np.diff(np.pad(row.astype(np.int8),(1,1))))
        runs={(int(a),int(b)) for a,b in zip(edges[::2],edges[1::2])}
        for key,top in list(active.items()):
            if key not in runs:rects.append((*key,top,y));del active[key]
        for key in sorted(runs):active.setdefault(key,y)
        if len(rects)+len(active)>20000:raise ValueError("Mask too fragmented; simplify the selection")
    for key,top in active.items():rects.append((*key,top,mask.shape[0]))
    return " ".join(f"M{x} {y}H{X}V{Y}H{x}Z" for x,X,y,Y in rects)

def trace_region(image,box,*,runtime,points=None,mask=None):
    rgb,target,support,partial=prepare_crop(image,box,points=points,mask=mask)
    with TemporaryDirectory(prefix="vs-region-first-") as tmp:
        p=Path(tmp);rgb.save(p/"input.png",compress_level=1)
        trace_cell(p/"input.png",p/"trace.svg",runtime=runtime,engine="cell-precision-64")
        d=SVGDocument(p/"trace.svg")
        if d.viewbox!=(0,0,*target.size):raise ValueError("Local trace registration differs")
        root=deepcopy(d.root);used={n.get("id") for n in root.iter()}
        def fresh(prefix):
            i=1
            while prefix+str(i) in used:i+=1
            k=prefix+str(i);used.add(k);return k
        # Retain all original defs and original geometry in a single editable group.
        group=ET.Element(S+"g",{"id":fresh("vs-region-object-"),"data-name":"Region-first object","data-vs-scientific-object":"candidate"})
        for child in list(root):
            if tag(child) in OBJECTS:root.remove(child);group.append(child)
            elif tag(child) not in DEFS|{"metadata","title","desc"}:raise ValueError("Unsupported trace child")
        if not len(group):raise ValueError("No vector geometry")
        if not support.all():
            defs=ET.SubElement(root,S+"defs")
            clip_id=fresh("vs-region-clip-")
            clip=ET.SubElement(defs,S+"clipPath",{"id":clip_id,"clipPathUnits":"userSpaceOnUse"})
            ET.SubElement(clip,S+"path",{"id":fresh("vs-region-mask-"),"d":mask_path(support)})
            group.set("clip-path","url(#"+clip_id+")")
        root.append(group)
        data=xml(root);out=p/"object.svg";out.write_bytes(data)
        facts=audit_svg(out,strict_ids=True,allow_raster=False)
        if facts["status"]!="PASS":raise ValueError("Region native vector audit failed: "+str(facts["errors"])[:300])
        preview=SVGDocument(out).preview();rgba=np.asarray(preview)
        if preview.size!=target.size or (rgba[:,:,3][~support]!=0).any() or not (rgba[:,:,3][support]>0).any():
            raise ValueError("Vector does not respect reviewed silhouette")
        error=np.abs(np.asarray(white(preview),dtype=np.int16)-np.asarray(white(target),dtype=np.int16))
        report={"source_box":list(box),"foreground_pixels":int(support.sum()),"outside_alpha_pixels":0,
                "visible_support_fraction":float((rgba[:,:,3][support]>0).mean()),
                "foreground_rgb_mae":float(error[support].mean()),"native_vector_nodes":facts["vector_element_count"],
                "raster_nodes":facts["raster_node_count"],"native_clip_used":not bool(support.all()),
                "source_partial_alpha_flattened":partial,"semantic_completeness_verified":False,
                "group_id":group.get("id"),"review_required":True}
        return {"svg":data,"reference":target,"preview":preview,"report":report}

def save_result(result,path,*,confirmed=False):
    if confirmed is not True:raise ValueError("Review the result first")
    path=Path(path)
    if path.suffix.lower()!=".svg" or path.exists() or path.is_symlink():raise ValueError("Choose a new SVG file")
    with TemporaryDirectory(prefix=".vs-region-save-",dir=path.parent) as tmp:
        p=Path(tmp)/"object.svg";p.write_bytes(result["svg"])
        if audit_svg(p,strict_ids=True,allow_raster=False)["status"]!="PASS":raise ValueError("SVG audit failed")
        os.link(p,path)
    return path
