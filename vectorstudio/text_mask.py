"""Restore all source pixels outside explicitly reviewed text polygons.

This is a raster working-copy guard BEFORE vector tracing. It does not
guarantee identical vectors or recovered geometry inside the polygons.
"""
import math
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

def protect(source,cleaned,output,rows):
    with Image.open(source) as im:
        if im.width*im.height>16_000_000:raise ValueError("Source exceeds 16MP")
        original=np.array(im.convert("RGBA"))
    H,W=original.shape[:2]
    with Image.open(cleaned) as im:
        if im.size!=(W,H):raise ValueError("Cleaned canvas mismatch")
        modified=np.array(im.convert("RGBA"))
    mask=Image.new("1",(W,H),0)
    draw=ImageDraw.Draw(mask)
    for row in rows:
        p=row["ocr_polygon"]
        if len(p)!=4 or any(len(v)!=2 or not all(math.isfinite(x) for x in v) or not 0<=v[0]<=W or not 0<=v[1]<=H for v in p):
            raise ValueError("Reviewed polygon outside canvas")
        points=[tuple(v) for v in p]
        if abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(points,points[1:]+points[:1])))/2<4:
            raise ValueError("Degenerate reviewed polygon")
        draw.polygon(points,fill=1)
    inside=np.asarray(mask,dtype=bool)
    count=int(inside.sum())
    if not count or count>W*H*.45:raise ValueError("Reviewed text polygons cover more than the supported area")
    corrected=0;inside_changes=0
    # Bound temporary signed/boolean buffers to a strip of rows.
    for y in range(0,H,128):
        a=original[y:y+128];b=modified[y:y+128];m=inside[y:y+128]
        changed=np.any(a!=b,axis=2)
        corrected+=int(np.count_nonzero(changed & ~m))
        inside_changes+=int(np.count_nonzero(changed & m))
        b[~m]=a[~m]
        if np.any(a[~m]!=b[~m]):raise RuntimeError("Outside-polygon guard failed")
    if not inside_changes:raise ValueError("No text removal within reviewed polygons")
    output=Path(output)
    if output.exists() or output.is_symlink():raise ValueError("Choose a new working-copy PNG")
    Image.fromarray(modified).save(output,format="PNG")
    return {"approved_mask_pixels":count,"restored_outside_pixels":corrected,"changed_inside_pixels":inside_changes,"outside_pixels_equal_source":True,"scope":"pretrace working image only","human_review_required":True}
