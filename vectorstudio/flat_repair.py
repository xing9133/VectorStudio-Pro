"""Opt-in correction of flat-color OCR inpainting artifacts.

Only modify pixels already changed by local removal and inside approved
polygons. Use a narrow ring of untouched source pixels as evidence of a
flat background. Do not infer missing lines, arrows or complex textures.
"""
from pathlib import Path
import cv2
import numpy as np
from PIL import Image,ImageDraw

def repair(source,local_clean,destination,approved):
    with Image.open(source) as im:original=np.array(im.convert("RGBA"))
    with Image.open(local_clean) as im:local=np.array(im.convert("RGBA"))
    if original.shape!=local.shape:raise ValueError("OCR canvas mismatch")
    if original.shape[0]*original.shape[1]>4_000_000:raise ValueError("Flat repair supports at most 4 megapixels")
    allowed=Image.new("L",(original.shape[1],original.shape[0]))
    draw=ImageDraw.Draw(allowed)
    for row in approved:draw.polygon([tuple(p) for p in row["ocr_polygon"]],fill=255)
    changed=np.any(original!=local,axis=2)
    permitted=changed & (np.asarray(allowed)>0)
    result=local.copy()
    report={"candidate_components":0,"repaired_components":0,"modified_pixels":0,
            "outside_permitted_changes":0,"human_review_required":True}
    if permitted.sum()>permitted.size*.25:raise ValueError("Repair mask exceeds 25% of canvas")
    count,labels,stats,_=cv2.connectedComponentsWithStats(permitted.astype("uint8"),8)
    if count>10000:raise ValueError("Too many repair components")
    for k in range(1,count):
        x,y,w,h,area=map(int,stats[k])
        if area<3 or area>4000 or max(w,h)>160:continue
        report["candidate_components"]+=1
        a,b=max(0,x-4),max(0,y-4)
        c,d=min(original.shape[1],x+w+4),min(original.shape[0],y+h+4)
        component=labels[b:d,a:c]==k
        ring=(cv2.dilate(component.astype("uint8"),np.ones((5,5),np.uint8))>0)&~changed[b:d,a:c]
        samples=original[b:d,a:c][ring]
        if len(samples)<12 or np.any(samples[:,3]!=255):continue
        rgb=samples[:,:3].astype(np.int16)
        median=np.rint(np.median(rgb,axis=0)).astype(np.int16)
        deviation=np.abs(rgb-median).max(axis=1)
        # Every boundary sample must be near the same color, not a mixed edge.
        if deviation.max()>14 or np.percentile(deviation,90)>7:continue
        patch=result[b:d,a:c]
        if np.any(original[b:d,a:c][component,3]!=255):continue
        old=patch[component,:3].astype(np.int16)
        # Only fix a measurable residual relative to the evidenced background.
        if float(np.abs(old-median).mean())<1.5:continue
        patch[component,:3]=median.astype(np.uint8)
        report["repaired_components"]+=1
    modified=np.any(result!=local,axis=2)
    if np.any(modified & ~permitted):raise RuntimeError("Flat repair protection invariant failed")
    report["modified_pixels"]=int(modified.sum())
    Image.fromarray(result).save(destination,format="PNG")
    return report
