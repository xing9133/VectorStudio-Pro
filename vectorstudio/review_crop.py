"""Coordinate-preserving OCR label detail preview for large source diagrams."""
import math
from PIL import Image

def label_crop(polygon,size):
    w,h=size
    if len(polygon)!=4 or any(len(p)!=2 or not all(math.isfinite(v) for v in p) for p in polygon):
        raise ValueError("Invalid label polygon")
    xs,ys=zip(*polygon)
    x,y,X,Y=min(xs),min(ys),max(xs),max(ys)
    if not(0<=x<X<=w and 0<=y<Y<=h):raise ValueError("Label outside source")
    # Keep enough context to see neighboring arrows and superscripts.
    px=max(12,min(128,math.ceil((X-x)*.2)))
    py=max(12,min(128,math.ceil((Y-y)*.85)))
    return (max(0,math.floor(x)-px),max(0,math.floor(y)-py),
            min(w,math.ceil(X)+px),min(h,math.ceil(Y)+py))

def detail(image,polygon,viewport,max_zoom=6):
    box=label_crop(polygon,image.size)
    crop=image.crop(box)
    scale=min(max_zoom,max(1,viewport[0])/crop.width,max(1,viewport[1])/crop.height)
    new=(max(1,round(crop.width*scale)),max(1,round(crop.height*scale)))
    preview=crop.resize(new,Image.Resampling.LANCZOS)
    sx,sy=new[0]/crop.width,new[1]/crop.height
    points=[((a-box[0])*sx,(b-box[1])*sy) for a,b in polygon]
    return preview,points,box
