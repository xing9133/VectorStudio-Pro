"""Box-prompt SAM candidates and manual binary foreground correction.
No full-image SVG is required, no remote calls, no automatic approval.
"""
import math
import numpy as np
from PIL import Image,ImageDraw
from .region_first import validate_box
from .semantic_masks import normalize_model_masks
from .svg_document import white

def predict_box(image,box,predictor):
    x,y,X,Y=validate_box(image,box)
    # Retain local context around the requested rectangle, bounded to 1.5 MP.
    pad=24
    while True:
        a,b,A,B=max(0,x-pad),max(0,y-pad),min(image.width,X+pad),min(image.height,Y+pad)
        if (A-a)*(B-b)<=1_500_000:break
        pad//=2
    crop=image.crop((a,b,A,B))
    predictor.set_image(np.array(white(crop),dtype=np.uint8,copy=True))
    masks,scores,_=predictor.predict(point_coords=None,point_labels=None,
        box=np.array([x-a,y-b,X-a-1,Y-b-1],np.float32),multimask_output=True,return_logits=False)
    masks=normalize_model_masks(masks,(B-b,A-a));scores=np.asarray(scores)
    if scores.shape!=(len(masks),) or not np.isfinite(scores).all():raise ValueError("Invalid model scores")
    rows=[]
    for i,(m,score) in enumerate(zip(masks,scores)):
        local=m[y-b:Y-b,x-a:X-a].copy()
        if local.sum()<16:continue
        clipped=int(m.sum()-local.sum())
        if any(np.array_equal(local,r["mask"]) for r in rows):continue
        rows.append({"mask":local,"model_score":float(score),"model_index":i,
                     "clipped_pixels":clipped,"foreground_pixels":int(local.sum()),
                     "touches_box_edge":bool(local[0].any() or local[-1].any() or local[:,0].any() or local[:,-1].any())})
    if not rows:raise ValueError("No valid mask; enlarge the box or use manual lasso")
    return sorted(rows,key=lambda r:(-r["model_score"],r["model_index"]))

def paint(mask,points,radius,foreground):
    mask=np.asarray(mask)
    if mask.ndim!=2 or mask.dtype!=np.bool_ or mask.size>1_000_000:raise ValueError("Invalid mask")
    if type(radius) is not int or not 1<=radius<=64 or type(foreground) is not bool or not 1<=len(points)<=512:raise ValueError("Invalid brush")
    h,w=mask.shape
    if any(len(p)!=2 or not all(math.isfinite(v) for v in p) or not(0<=p[0]<w and 0<=p[1]<h) for p in points):raise ValueError("Brush outside crop")
    pts=[(round(x),round(y)) for x,y in points]
    im=Image.fromarray(mask.astype(np.uint8)*255);d=ImageDraw.Draw(im);fill=255 if foreground else 0
    if len(pts)>1:d.line(pts,fill=fill,width=2*radius+1,joint="curve")
    for x,y in pts:d.ellipse((x-radius,y-radius,x+radius,y+radius),fill=fill)
    return np.asarray(im)==255

def overlay(image,mask):
    a=np.array(white(image),copy=True)
    if mask.shape!=a.shape[:2]:raise ValueError("Mask size mismatch")
    a[mask]=(a[mask]*.55+np.array([24,174,145])*.45).astype(np.uint8)
    return Image.fromarray(a)
