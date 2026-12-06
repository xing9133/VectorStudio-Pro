"""Native cell morphology primitives, original stylized scientific schematics.

No disease-state inference: ramification/roundness are graphical parameters,
not diagnostic markers or evidence of activation.
"""
import math
from xml.etree import ElementTree as ET

DEFAULTS={
    "microglia":{"width":170,"height":145,"branches":6,"branch_length":.8,"soma_ratio":.25,"color":"#80B9A8","outline":"#3E786A","nucleus_color":"#627CA0","detail":1},
    "astrocyte":{"width":180,"height":155,"branches":7,"branch_length":.85,"soma_ratio":.29,"color":"#D3ABCF","outline":"#8A5F89","nucleus_color":"#7D658D","detail":1},
    "macrophage":{"width":170,"height":145,"ruffles":9,"soma_ratio":.45,"color":"#E6C5A1","outline":"#A16B48","nucleus_color":"#9E83B1","detail":1},
    "neuron":{"width":190,"height":165,"branches":5,"branch_length":.85,"soma_ratio":.24,"color":"#E5C58C","outline":"#98723F","nucleus_color":"#8C91B7","detail":1},
    "cell_section":{"width":200,"height":170,"soma_ratio":.34,"organelles":3,"color":"#D8E8EF","outline":"#688BA0","nucleus_color":"#9BAFD0","detail":1},
}
LABELS={"microglia":"小胶质细胞（形态示意）","astrocyte":"星形胶质细胞（示意）","macrophage":"巨噬细胞（示意）","neuron":"神经元（示意）","cell_section":"细胞剖面（通用示意）"}
RANGES={"branch_length":(.25,1),"soma_ratio":(.18,.55)}
COUNTS={"branches":(3,10),"ruffles":(4,14),"organelles":(0,4)}

def build(kind,p,g,add,f,native):
    a,b=p["width"]/2,p["height"]/2
    s=p["soma_ratio"]
    outline,color=p["outline"],p["color"]
    def xy(angle,r):return a*r*math.cos(angle),b*r*math.sin(angle)
    def path(points):
        # Smooth closed contour through a cyclic list using Catmull-Rom cubics.
        n=len(points);d=f"M{f(points[0][0])} {f(points[0][1])}"
        for i in range(n):
            u,v,w,z=(points[(i+j)%n] for j in (-1,0,1,2))
            c1=(v[0]+(w[0]-u[0])/6,v[1]+(w[1]-u[1])/6)
            c2=(w[0]-(z[0]-v[0])/6,w[1]-(z[1]-v[1])/6)
            d+=f" C{f(c1[0])} {f(c1[1])} {f(c2[0])} {f(c2[1])} {f(w[0])} {f(w[1])}"
        return d+" Z"
    def strand(d,width):
        add("path",d=d,fill="none",stroke=outline,stroke_width=width+1.5,stroke_linecap="round",stroke_linejoin="round")
        add("path",d=d,fill="none",stroke=color,stroke_width=width,stroke_linecap="round",stroke_linejoin="round")
    def nucleus(cx,cy,rx,ry):
        add("ellipse",cx=cx,cy=cy,rx=rx,ry=ry,fill=p["nucleus_color"],stroke=outline,stroke_width=1.2)
        if p["detail"]:
            add("ellipse",cx=cx-rx*.2,cy=cy-ry*.12,rx=rx*.27,ry=ry*.29,fill="#F1EAF5",stroke=outline,stroke_width=.7)
    if kind in ("microglia","astrocyte","neuron"):
        n=p["branches"]
        for i in range(n):
            ang=(-math.pi/2+2*math.pi*i/n) if kind!="neuron" else (-math.pi*.9+math.pi*1.8*i/max(1,n-1))
            # Neuronal axon is separately represented below.
            if kind=="neuron" and .28<ang/math.pi<.72:continue
            length=s+(1-s)*p["branch_length"]*(.91+.07*math.sin(i*2.1))
            start=xy(ang,s*.7);mid=xy(ang+.09*math.sin(i*1.9),s+(length-s)*.48);end=xy(ang,length)
            w=min(a,b)*(.075 if kind=="astrocyte" else .045)
            strand(f"M{f(start[0])} {f(start[1])} Q{f(mid[0])} {f(mid[1])} {f(end[0])} {f(end[1])}",w)
            if p["detail"]:
                for side in (-1,1):
                    tip=xy(ang+side*.20,min(1,length*1.03))
                    joint=xy(ang+side*.07,s+(length-s)*.66)
                    strand(f"M{f(mid[0])} {f(mid[1])} Q{f(joint[0])} {f(joint[1])} {f(tip[0])} {f(tip[1])}",max(1,w*.43))
        if kind=="neuron":
            strand(f"M0 {f(b*s*.65)} C{f(a*.04)} {f(b*.5)} {f(a*.22)} {f(b*.64)} {f(a*.12)} {f(b*.95)}",max(2,a*.04))
            for side in (-1,1):
                strand(f"M{f(a*.12)} {f(b*.8)} Q{f(a*(.12+side*.13))} {f(b*.87)} {f(a*(.12+side*.24))} {f(b*.98)}",1.8)
        pts=[xy(i*math.pi/6,s*(1+.10*math.sin(i*2.4))) for i in range(12)]
        add("path",d=path(pts),fill=color,stroke=outline,stroke_width=1.6)
        nucleus(-a*s*.07,b*s*.03,a*s*.48,b*s*.48)
    elif kind=="macrophage":
        n=p["ruffles"];pts=[xy(i*math.pi/n,.82+(.09 if i%2==0 else -.04)+.035*math.sin(i*1.7)) for i in range(2*n)]
        add("path",d=path(pts),fill=color,stroke=outline,stroke_width=2)
        rx,ry=a*s*.58,b*s*.68
        add("path",d=f"M{f(-rx)} 0 C{f(-rx)} {f(-ry)} {f(rx)} {f(-ry)} {f(rx)} {f(-ry*.28)} Q{f(rx*.15)} 0 {f(rx)} {f(ry*.38)} C{f(rx)} {f(ry)} {f(-rx)} {f(ry)} {f(-rx)} 0 Z",fill=p["nucleus_color"],stroke=outline,stroke_width=1.3)
        if p["detail"]:
            for i in range(6):
                x,y=xy(i*2.39996,.58)
                add("circle",cx=x,cy=y,r=min(a,b)*(.035+.008*(i%3)),fill="#F4E4CD",stroke=outline,stroke_width=.7)
    else:
        add("ellipse",cx=0,cy=0,rx=a*.96,ry=b*.96,fill=color,stroke=outline,stroke_width=2)
        nucleus(-a*.12,-b*.12,a*s,b*s)
        # Compose already-supported native organelle geometry, at fixed
        # schematic positions; these children remain editable separately.
        positions=((.48,-.28,"mitochondrion"),(.40,.45,"lysosome"),(-.47,.44,"mitochondrion"),(-.64,-.12,"lysosome"))
        for x,y,k in positions[:p["organelles"]]:
            _,part=native(k,{})
            scale=min(a,b)/230
            part.set("transform",f"translate({f(x*a)} {f(y*b)}) scale({f(scale)})")
            g.append(part)
        if p["detail"]:
            for i in range(10):
                x,y=xy(i*2.39996,.79)
                add("circle",cx=x,cy=y,r=1.5,fill=outline,opacity=.45)
