"""Grid snap for world-coordinate selection movement; no document mutation."""
import math

def snap_delta(box,dx,dy,origin,step=10.,tolerance=None):
    if not all(math.isfinite(v) for v in (*box,dx,dy,*origin,step)) or not 0<step<=10000:
        raise ValueError("Invalid snap geometry")
    if tolerance is not None and (not math.isfinite(tolerance) or tolerance<0):
        raise ValueError("Invalid snap tolerance")
    x,y,_,_=box;ox,oy=origin
    def axis(value,base,delta):
        dest=value+delta
        grid=base+round((dest-base)/step)*step
        correction=grid-dest
        return delta+correction if tolerance is None or abs(correction)<=tolerance else delta
    return axis(x,ox,dx),axis(y,oy,dy)
