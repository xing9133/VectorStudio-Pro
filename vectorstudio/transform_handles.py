"""Canvas transform handle geometry in SVG world coordinates."""
import math
HANDLES=("nw","n","ne","e","se","s","sw","w")
def positions(box):
    x,y,X,Y=box;cx=(x+X)/2;cy=(y+Y)/2
    return dict(zip(HANDLES,((x,y),(cx,y),(X,y),(X,cy),(X,Y),(cx,Y),(x,Y),(x,cy))))
def resize(box,handle,dx,dy,uniform=False):
    if handle not in HANDLES or not all(math.isfinite(v) for v in (*box,dx,dy)):raise ValueError("Invalid resize")
    x,y,X,Y=box;w=X-x;h=Y-y
    if min(w,h)<=0:raise ValueError("Empty selection")
    sx=1+(-dx if "w" in handle else dx)/w if ("w" in handle or "e" in handle) else 1.
    sy=1+(-dy if "n" in handle else dy)/h if ("n" in handle or "s" in handle) else 1.
    if uniform:
        if len(handle)==2:
            # Project the pointer displacement onto the original diagonal.
            sx=sy=(sx*w*w+sy*h*h)/(w*w+h*h)
        else:sx=sy=sx if handle in ("e","w") else sy
    sx=max(.01,min(100.,sx));sy=max(.01,min(100.,sy))
    pivot=(X if "w" in handle else x if "e" in handle else (x+X)/2,
           Y if "n" in handle else y if "s" in handle else (y+Y)/2)
    return {"sx":sx,"sy":sy,"pivot":pivot}
def rotate(box,start,end,snap=False):
    x,y,X,Y=box;cx,cy=(x+X)/2,(y+Y)/2
    if not all(math.isfinite(v) for v in (*box,*start,*end)):raise ValueError("Invalid rotation")
    if min(math.hypot(start[0]-cx,start[1]-cy),math.hypot(end[0]-cx,end[1]-cy))<1e-8:raise ValueError("Rotation pointer is at pivot")
    angle=math.degrees(math.atan2(end[1]-cy,end[0]-cx)-math.atan2(start[1]-cy,start[0]-cx))
    angle=(angle+180)%360-180
    if snap:angle=round(angle/15)*15
    return {"angle":angle,"pivot":(cx,cy)}
def outline(box,params):
    x,y,X,Y=box;px,py=params["pivot"];a=math.radians(params.get("angle",0))
    c,s=math.cos(a),math.sin(a)
    result=[]
    for u,v in ((x,y),(X,y),(X,Y),(x,Y)):
        dx=(u-px)*params.get("sx",1);dy=(v-py)*params.get("sy",1)
        result.append((px+c*dx-s*dy,py+s*dx+c*dy))
    return result
