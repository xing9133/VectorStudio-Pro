"""Layered original organelle illustrations with explicit native topology.

Use separate component kinds so earlier saved component fingerprints remain valid.
The inner mitochondrial membrane is a continuous closed path with inward folds,
not a set of disconnected decorative strokes. This is a schematic cross section.
"""
DEFAULTS={
    "mitochondrion_pro":{"width":180,"height":100,"cristae":5,"color":"#E4AE78","membrane":"#925C40","matrix_color":"#FFF0D9","highlight_color":"#F7D6B2"},
    "bilayer_pro":{"length":240,"spacing":14,"head_radius":5,"tail_length":14,"curvature":0,"head_color":"#83BDD0","tail_color":"#4D798B","highlight_color":"#D9EDF4"},
}
DEFAULTS.update({
    "microglia_pro":{"width":190,"height":160,"branches":7,"branch_length":.85,"soma_ratio":.26,"color":"#7AB6A4","outline":"#3A756A","nucleus_color":"#6482A8","highlight_color":"#DCEFE7","detail":1},
    "astrocyte_pro":{"width":195,"height":165,"branches":6,"branch_length":.88,"soma_ratio":.30,"color":"#C5A2CA","outline":"#805984","nucleus_color":"#806A9B","highlight_color":"#F0E0F1","detail":1},
    "macrophage_pro":{"width":180,"height":155,"ruffles":10,"soma_ratio":.46,"color":"#E7BC91","outline":"#996642","nucleus_color":"#927AA8","highlight_color":"#FAE9D4","detail":1},
})
LABELS={"mitochondrion_pro":"线粒体（精细连续内膜）","bilayer_pro":"磷脂双分子层（层次化）"}
LABELS.update({"microglia_pro":"小胶质细胞（精细矢量渐变）","astrocyte_pro":"星形胶质细胞（精细矢量渐变）","macrophage_pro":"巨噬细胞（精细矢量渐变）"})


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
    elif kind=="bilayer_pro":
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

    else:
        import math
        from xml.etree import ElementTree as ET
        a,b=p["width"]/2,p["height"]/2;s=p["soma_ratio"]
        T=lambda name:g.tag.rsplit("}",1)[0]+"}"+name
        defs=ET.SubElement(g,T("defs"))
        for key,colors in (("cell-body",(p["highlight_color"],p["color"],p["color"])),("cell-nucleus",("#E4DCEC",p["nucleus_color"],p["nucleus_color"]))):
            gradient=ET.SubElement(defs,T("linearGradient"),{"id":key,"x1":"0","y1":"0","x2":"0","y2":"1"})
            for offset,color in zip(("0",".48","1"),colors):
                ET.SubElement(gradient,T("stop"),{"offset":offset,"stop-color":color})
        fill="url(#cell-body)";nfill="url(#cell-nucleus)"
        outline=p["outline"]
        def polar(angle,r):return (a*r*math.cos(angle),b*r*math.sin(angle))
        def coord(pt):return f"{f(pt[0])} {f(pt[1])}"
        def contour(pts):
            d="M"+coord(pts[0]);n=len(pts)
            for i in range(n):
                u,v,w,z=(pts[(i+j)%n] for j in (-1,0,1,2))
                c1=tuple(v[k]+(w[k]-u[k])/6 for k in (0,1))
                c2=tuple(w[k]-(z[k]-v[k])/6 for k in (0,1))
                d+=" C"+coord(c1)+" "+coord(c2)+" "+coord(w)
            return d+" Z"
        def process(start,end,bend,width):
            # Closed taper, smooth curved edges, independently editable.
            dx,dy=end[0]-start[0],end[1]-start[1];norm=math.hypot(dx,dy)
            if norm<1:return
            nx,ny=-dy/norm,dx/norm
            def at(t,w):
                return (start[0]+dx*t+nx*(bend*math.sin(math.pi*t)+w),start[1]+dy*t+ny*(bend*math.sin(math.pi*t)+w))
            d="M"+coord(at(0,width))+" C"+coord(at(.3,width*.86))+" "+coord(at(.75,width*.34))+" "+coord(end)+" C"+coord(at(.75,-width*.34))+" "+coord(at(.3,-width*.86))+" "+coord(at(0,-width))+" Z"
            add("path",d=d,fill=fill,stroke=outline,stroke_width=.8,stroke_linejoin="round")
        if kind=="macrophage_pro":
            n=p["ruffles"]
            pts=[polar(i*math.pi/n,.80+(.09 if i%2==0 else -.03)+.04*math.sin(i*2.1)) for i in range(2*n)]
            add("path",d=contour(pts),fill=fill,stroke=outline,stroke_width=1.9)
            rx,ry=a*s*.65,b*s*.67
            d=f"M{f(-rx)} 0 C{f(-rx)} {f(-ry)} {f(rx)} {f(-ry)} {f(rx)} {f(-ry*.35)} Q{f(rx*.13)} 0 {f(rx)} {f(ry*.35)} C{f(rx)} {f(ry)} {f(-rx)} {f(ry)} {f(-rx)} 0 Z"
            add("path",d=d,fill=nfill,stroke=outline,stroke_width=1.1)
            if p["detail"]:
                for i in range(9):
                    x,y=polar(i*2.399963,.56+.05*(i%2))
                    r=min(a,b)*(.035+.012*(i%3))
                    add("circle",cx=x,cy=y,r=r,fill="#F8E2C7",stroke=outline,stroke_width=.75)
                    add("ellipse",cx=x-r*.2,cy=y-r*.2,rx=r*.32,ry=r*.25,fill="#FFFFFF",fill_opacity=.7)
        else:
            n=p["branches"];base=min(a,b)*(.11 if kind=="astrocyte_pro" else .065)
            for i in range(n):
                angle=-math.pi/2+2*math.pi*i/n+.06*math.sin(i*2.4)
                reach=s+(1-s)*p["branch_length"]*(.9+.08*math.sin(i*1.9))
                start=polar(angle,s*.65);end=polar(angle,reach)
                process(start,end,base*.8*math.sin(i*2.1),base)
                if p["detail"]:
                    for side in (-1,1):
                        joint=polar(angle,s+(reach-s)*.45)
                        tip=polar(angle+side*.23,min(1,reach*.95))
                        process(joint,tip,side*base*.65,base*.46)
                        distal=polar(angle+side*.16,s+(reach-s)*.75)
                        twig=polar(angle+side*.35,min(1,reach*.99))
                        process(distal,twig,side*base*.3,base*.22)
            pts=[polar(i*math.pi/8,s*(1+.12*math.sin(i*2.3))) for i in range(16)]
            add("path",d=contour(pts),fill=fill,stroke=outline,stroke_width=1.25)
            add("ellipse",cx=-a*s*.08,cy=b*s*.04,rx=a*s*.47,ry=b*s*.51,fill=nfill,stroke=outline,stroke_width=1)
        if p["detail"]:
            add("ellipse",cx=-a*s*.18,cy=-b*s*.11,rx=a*s*.13,ry=b*s*.11,fill="#F2EAF5",fill_opacity=.9)
