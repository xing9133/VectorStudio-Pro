"""Layered original organelle illustrations with explicit native topology.

Use separate component kinds so earlier saved component fingerprints remain valid.
The inner mitochondrial membrane is a continuous closed path with inward folds,
not a set of disconnected decorative strokes. This is a schematic cross section.
"""
DEFAULTS={
    "mitochondrion_pro":{"width":180,"height":100,"cristae":5,"color":"#E4AE78","membrane":"#925C40","matrix_color":"#FFF0D9","highlight_color":"#F7D6B2"},
    "bilayer_pro":{"length":240,"spacing":14,"head_radius":5,"tail_length":14,"curvature":0,"head_color":"#83BDD0","tail_color":"#4D798B","highlight_color":"#D9EDF4"},
}
LABELS={"mitochondrion_pro":"线粒体（精细连续内膜）","bilayer_pro":"磷脂双分子层（层次化）"}

def build(kind,p,g,add,f,native):
    if kind=="mitochondrion_pro":
        a,b=p["width"]/2,p["height"]/2
        outer=f"M{f(-a)} 0 C{f(-a)} {f(-b*1.05)} {f(-a*.52)} {f(-b)} 0 {f(-b*.92)} C{f(a*.6)} {f(-b*.95)} {f(a)} {f(-b*.8)} {f(a)} 0 C{f(a)} {f(b*.84)} {f(a*.5)} {f(b)} 0 {f(b*.9)} C{f(-a*.65)} {f(b)} {f(-a)} {f(b*.8)} {f(-a)} 0 Z"
        add("path",d=outer,fill=p["color"],stroke=p["membrane"],stroke_width=2.2)
        # Membrane band highlight, kept as an editable stroke.
        add("path",d=f"M{f(-a*.88)} {f(-b*.14)} C{f(-a*.75)} {f(-b*.87)} {f(a*.34)} {f(-b*.88)} {f(a*.74)} {f(-b*.48)}",fill="none",stroke=p["highlight_color"],stroke_width=2.8,stroke_linecap="round")
        # Upper and lower edges form one closed matrix contour, interrupted by
        # narrow U-shaped membrane invaginations. Outer membrane stays separate.
        left,right=-a*.68,a*.68
        ytop,ybottom=-b*.64,b*.64
        d=f"M{f(left)} {f(ytop)}"
        n=p["cristae"]
        def folds(d,x0,x1,y,sign,count):
            span=(x1-x0)/max(1,count)
            for i in range(count):
                center=x0+span*(i+.5);half=abs(span)*.13;direction=1 if span>0 else -1
                x=center-direction*half;X=center+direction*half
                tip=y+sign*b*(.64 if i%2==0 else .51)
                d+=f" L{f(x)} {f(y)} C{f(x)} {f(y+sign*b*.16)} {f(x)} {f(tip)} {f(center)} {f(tip)} C{f(X)} {f(tip)} {f(X)} {f(y+sign*b*.16)} {f(X)} {f(y)}"
            return d+f" L{f(x1)} {f(y)}"
        d=folds(d,left,right,ytop,1,(n+1)//2)
        d+=f" C{f(a*.88)} {f(ytop)} {f(a*.9)} {f(ybottom)} {f(right)} {f(ybottom)}"
        d=folds(d,right,left,ybottom,-1,n//2)
        d+=f" C{f(-a*.9)} {f(ybottom)} {f(-a*.88)} {f(ytop)} {f(left)} {f(ytop)} Z"
        add("path",d=d,fill=p["matrix_color"],stroke=p["membrane"],stroke_width=1.7,stroke_linejoin="round")
        # Subtle matrix highlight, away from folds; no fake organelle data.
        add("ellipse",cx=-a*.04,cy=0,rx=a*.13,ry=b*.075,fill="#FFFFFF",fill_opacity=.38)
    else:
        import math
        L,s,r,t,c=(p[k] for k in ("length","spacing","head_radius","tail_length","curvature"))
        n=max(2,int(L/s)+1);gap=t+r+1
        for i in range(n):
            x=-L/2+i*L/(n-1);u=2*x/L;y=c*u*u
            slope=4*c*u/L;norm=math.hypot(1,slope);nx,ny=-slope/norm,1/norm;tx,ty=1/norm,slope/norm
            for sign in (-1,1):
                hx,hy=x+sign*gap*nx,y+sign*gap*ny
                for side in (-1,1):
                    ax,ay=hx+side*r*.38*tx-sign*r*.8*nx,hy+side*r*.38*ty-sign*r*.8*ny
                    bx,by=ax-sign*t*.55*nx+side*r*.4*tx,ay-sign*t*.55*ny+side*r*.4*ty
                    ex,ey=ax-sign*t*nx+side*r*.1*tx,ay-sign*t*ny+side*r*.1*ty
                    add("path",d=f"M{f(ax)} {f(ay)} Q{f(bx)} {f(by)} {f(ex)} {f(ey)}",fill="none",stroke=p["tail_color"],stroke_width=1.65,stroke_linecap="round")
                add("circle",cx=hx,cy=hy,r=r,fill=p["head_color"],stroke=p["tail_color"],stroke_width=.85)
                add("ellipse",cx=hx-r*.22,cy=hy-r*.23,rx=r*.42,ry=r*.30,fill=p["highlight_color"])
