"""Native PowerPoint standard-shape route for a strict subset of flat SVG.

No fallback to bitmaps. Complex paths remain the responsibility of the existing
cell_su7 bridge. Gradient support is limited to axis-aligned object-bounding-box
linear fills. Text uses native runs; font substitution needs visual review.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import math
import os
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .svg_document import SVGDocument,tag,NS
from .pptx_export import A,P,Unsupported
from .cell_engine import safe_svg

S="{"+NS+"}"
HEX=re.compile(r"#[0-9a-fA-F]{6}")
SHAPES={"rect","circle","ellipse","line","text"}
COMMON={"id","fill","fill-opacity","stroke","stroke-opacity","stroke-width","opacity"}
GEOMETRY={"rect":{"x","y","width","height","rx","ry"},"circle":{"cx","cy","r"},
          "ellipse":{"cx","cy","rx","ry"},"line":{"x1","y1","x2","y2"},
          "text":{"x","y","font-size","font-family","font-weight","font-style","text-anchor"}}

def number(node,key,default=None):
    value=node.get(key,default)
    if value is None:raise Unsupported("Missing "+key)
    try:v=float(value)
    except (TypeError,ValueError) as exc:raise Unsupported("Unitless number required: "+key) from exc
    if not math.isfinite(v):raise Unsupported("Invalid "+key)
    return v

def alpha(node,key):
    v=number(node,key,"1")
    if not 0<=v<=1:raise Unsupported("Invalid opacity")
    return v

def color(v):
    if v=="black":v="#000000"
    if v=="white":v="#ffffff"
    if not HEX.fullmatch(v):raise Unsupported("Use RGB hex colors or none")
    return v[1:].upper()

def grad_fraction(value):
    try:v=float(value[:-1])/100 if value.endswith("%") else float(value)
    except ValueError as exc:raise Unsupported("Invalid gradient fraction") from exc
    if not 0<=v<=1:raise Unsupported("Gradient outside object bounding box")
    return v

def gradients(root):
    result={}
    for defs in root.findall(S+"defs"):
        if defs.attrib:raise Unsupported("Unsupported defs attributes")
        for g in defs:
            if tag(g)!="linearGradient" or set(g.attrib)-{"id","x1","x2","y1","y2","gradientUnits","spreadMethod"}:
                raise Unsupported("Only simple linear gradients supported")
            if not g.get("id") or g.get("gradientUnits","objectBoundingBox")!="objectBoundingBox" or g.get("spreadMethod","pad")!="pad":
                raise Unsupported("Unsupported gradient coordinate mode")
            xy=tuple(grad_fraction(g.get(k,d)) for k,d in (("x1","0"),("y1","0"),("x2","1"),("y2","0")))
            angles={(0,0,1,0):0,(1,0,0,0):180,(0,0,0,1):90,(0,1,0,0):270}
            # An orthogonal offset does not affect an axis-aligned gradient.
            x,y,X,Y=xy
            if x==X and {y,Y}=={0.,1.}:angle=90 if Y>y else 270
            elif y==Y and {x,X}=={0.,1.}:angle=0 if X>x else 180
            else:raise Unsupported("Gradient must cover the full horizontal or vertical axis")
            stops=[]
            for stop in g:
                if tag(stop)!="stop" or set(stop.attrib)-{"id","offset","stop-color","stop-opacity"} or len(stop):
                    raise Unsupported("Unsupported gradient stop")
                stops.append((grad_fraction(stop.get("offset","0")),color(stop.get("stop-color","black")),alpha(stop,"stop-opacity")))
            if len(stops)<2 or stops[0][0]!=0 or stops[-1][0]!=1 or any(a[0]>=b[0] for a,b in zip(stops,stops[1:])):
                raise Unsupported("Gradient requires increasing stops from 0 to 1")
            result[g.get("id")]=(angle,stops)
    return result

def inspect(source):
    safe_svg(Path(source))
    data=Path(source).read_bytes().decode("utf-8-sig")
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet",data,re.I):
        raise Unsupported("Unsupported XML")
    root=ET.fromstring(data)
    if root.tag!=S+"svg" or set(root.attrib)-{"id","viewBox","width","height","version"}:
        raise Unsupported("Unsupported root attributes")
    try:x,y,w,h=map(float,root.get("viewBox","").replace(","," ").split())
    except ValueError as exc:raise Unsupported("Invalid viewBox") from exc
    if not all(math.isfinite(v) for v in (x,y,w,h)) or (x,y)!=(0,0) or not 0<w<=16000 or not 0<h<=16000 or not .075<=h/w<=4.2:
        raise Unsupported("Unsupported slide dimensions")
    if ("width" in root.attrib)!=("height" in root.attrib):raise Unsupported("Incomplete viewport")
    if "width" in root.attrib:
        W,H=number(root,"width"),number(root,"height")
        if min(W,H)<=0 or not math.isclose(W/H,w/h,rel_tol=1e-6):raise Unsupported("Viewport mismatch")
    seen=set()
    for el in root.iter():
        key=el.get("id")
        if key in seen:raise Unsupported("Duplicate ID")
        if key:seen.add(key)
    gr=gradients(root)
    nodes=[]
    for el in root:
        if tag(el)=="defs":continue
        kind=tag(el)
        if el.tag!=S+kind or kind not in SHAPES or len(el):
            raise Unsupported("Native standard mode supports only flat rectangles, ellipses, straight lines and plain text")
        if set(el.attrib)-COMMON-GEOMETRY[kind]-{k for k in el.attrib if k.startswith("data-")}:
            raise Unsupported("Unsupported standard object attributes")
        if kind=="rect" and (number(el,"rx","0")!=0 or number(el,"ry","0")!=0):
            raise Unsupported("Rounded rectangles require the path backend")
        opacity=alpha(el,"opacity");fa=alpha(el,"fill-opacity");sa=alpha(el,"stroke-opacity")
        fill=el.get("fill","none" if kind=="line" else "black")
        stroke=el.get("stroke","none")
        # Group compositing of overlapping fill and stroke differs from native paint alpha.
        if opacity!=1 and fill!="none" and stroke!="none":
            raise Unsupported("Combined fill/stroke object opacity needs the path backend")
        match=re.fullmatch(r"url\(#([\w.-]+)\)",fill)
        if match:
            if match[1] not in gr or kind in {"line","text"}:raise Unsupported("Unsupported gradient fill")
        elif fill!="none":color(fill)
        if stroke!="none":color(stroke)
        if number(el,"stroke-width","1")<0:raise Unsupported("Negative stroke width")
        if kind=="text":
            if not el.text or not el.text.strip() or any(ord(c)<32 for c in el.text) or fill=="none" or stroke!="none":
                raise Unsupported("Unsupported text content or paint")
            if el.get("font-weight","normal") not in {"normal","400","bold","700"} or el.get("font-style","normal") not in {"normal","italic"} or el.get("text-anchor","start") not in {"start","middle","end"}:
                raise Unsupported("Unsupported text style")
        nodes.append(el)
    if not nodes or len(nodes)>10000:raise Unsupported("Invalid object count")
    return root,(w,h),gr,nodes

def solid(parent,value,opacity):
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.oxml.ns import qn
    for child in list(parent):
        if child.tag in {qn("a:noFill"),qn("a:solidFill"),qn("a:gradFill"),qn("a:blipFill"),qn("a:pattFill"),qn("a:grpFill")}:
            parent.remove(child)
    if value=="none":element=OxmlElement("a:noFill")
    else:
        element=OxmlElement("a:solidFill")
        rgb=OxmlElement("a:srgbClr");rgb.set("val",color(value))
        a=OxmlElement("a:alpha");a.set("val",str(round(opacity*100000)));rgb.append(a);element.append(rgb)
    # DrawingML fill follows geometry and precedes line/effects.
    # Run fill must precede font declarations (a:latin, a:ea, a:cs);
    # shape fill follows geometry and precedes line/effect properties.
    following={"a:ln","a:effectLst","a:effectDag","a:scene3d","a:sp3d","a:extLst"}
    if parent.tag==qn("a:rPr"):
        following|={"a:highlight","a:uLnTx","a:uLn","a:uFillTx","a:uFill","a:latin","a:ea","a:cs","a:sym","a:hlinkClick","a:hlinkMouseOver","a:rtl"}
    index=next((i for i,c in enumerate(parent) if c.tag in {qn(t) for t in following}),len(parent))
    parent.insert(index,element)

def gradient(parent,spec,opacity):
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.oxml.ns import qn
    solid(parent,"none",1)
    placeholder=parent.find(qn("a:noFill"));index=list(parent).index(placeholder);parent.remove(placeholder)
    grad=OxmlElement("a:gradFill");grad.set("rotWithShape","1")
    gs=OxmlElement("a:gsLst")
    angle,stops=spec
    for pos,rgb,a in stops:
        stop=OxmlElement("a:gs");stop.set("pos",str(round(pos*100000)))
        c=OxmlElement("a:srgbClr");c.set("val",rgb)
        al=OxmlElement("a:alpha");al.set("val",str(round(a*opacity*100000)));c.append(al)
        stop.append(c);gs.append(stop)
    grad.append(gs);lin=OxmlElement("a:lin");lin.set("ang",str(angle*60000));lin.set("scaled","0");grad.append(lin)
    parent.insert(index,grad)

def export(source,output):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE,MSO_CONNECTOR
    from pptx.enum.text import PP_ALIGN,MSO_AUTO_SIZE
    from pptx.util import Pt
    source,output=Path(source),Path(output)
    if output.suffix.lower()!=".pptx" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new PPTX path")
    before=sha256(source.read_bytes()).digest()
    _,(w,h),gr,nodes=inspect(source)
    prs=Presentation()
    # Use a proportional 12-inch long side, meeting native Office size limits.
    # The preflight aspect ratio keeps the short side above 0.9 inch.
    k=10972800/max(w,h)
    prs.slide_width=round(w*k);prs.slide_height=round(h*k)
    slide=prs.slides.add_slide(prs.slide_layouts[6])
    count=text_count=grad_count=connector_count=0
    expected=[]
    def emu(v):return round(v*k)
    for i,el in enumerate(nodes):
        kind=tag(el);n=lambda key,default=None:number(el,key,default)
        opacity=alpha(el,"opacity")
        fill=el.get("fill","none" if kind=="line" else "black");stroke=el.get("stroke","none")
        if kind=="line":
            if stroke=="none" or n("stroke-width","1")==0:raise Unsupported("Invisible line")
            coords=[n(t,"0") for t in ("x1","y1","x2","y2")]
            shape=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*[emu(v) for v in coords])
            connector_count+=1
        elif kind=="text":
            fs=n("font-size","16");x,y=n("x","0"),n("y","0")
            if fs<=0:raise Unsupported("Invalid font size")
            # Conservative box sizing; SVG baseline vs Office font metrics can differ.
            import unicodedata
            units=sum(1.15 if unicodedata.east_asian_width(c) in {"W","F"} else .85 for c in el.text)
            tw=max(fs*2,fs*(units+.4));th=fs*1.55
            anchor=el.get("text-anchor","start")
            left=x-{"start":0,"middle":.5,"end":1}[anchor]*tw;top=y-fs*1.12
            if left<0 or top<0 or left+tw>w or top+th>h:raise Unsupported("Native text box may clip at canvas edge")
            shape=slide.shapes.add_textbox(emu(left),emu(top),emu(tw),emu(th))
            tf=shape.text_frame
            tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
            tf.word_wrap=False;tf.auto_size=MSO_AUTO_SIZE.NONE
            p=tf.paragraphs[0];p.alignment={"start":PP_ALIGN.LEFT,"middle":PP_ALIGN.CENTER,"end":PP_ALIGN.RIGHT}[anchor]
            run=p.add_run();run.text=el.text
            font=run.font;font.name=el.get("font-family","Arial").split(",")[0].strip(" '\"")
            font.size=Pt(fs*k/12700);font.bold=el.get("font-weight") in {"bold","700"};font.italic=el.get("font-style")=="italic"
            solid(run._r.get_or_add_rPr(),fill,opacity*alpha(el,"fill-opacity"))
            text_count+=1
        else:
            if kind=="rect":
                x,y,sw,sh=n("x","0"),n("y","0"),n("width"),n("height")
                typ=MSO_SHAPE.RECTANGLE
            else:
                rx=n("r") if kind=="circle" else n("rx");ry=rx if kind=="circle" else n("ry")
                x,y,sw,sh=n("cx","0")-rx,n("cy","0")-ry,2*rx,2*ry;typ=MSO_SHAPE.OVAL
            if min(sw,sh)<=0:raise Unsupported("Nonpositive shape dimensions")
            shape=slide.shapes.add_shape(typ,emu(x),emu(y),emu(sw),emu(sh))
        shape.name=f"VS_{i+1:05d}"
        if kind!="text":
            props=shape._element.spPr
            match=re.fullmatch(r"url\(#([\w.-]+)\)",fill)
            if match:gradient(props,gr[match[1]],opacity*alpha(el,"fill-opacity"));grad_count+=1
            else:solid(props,fill,opacity*alpha(el,"fill-opacity"))
            line=props.get_or_add_ln();line.set("w",str(emu(n("stroke-width","1"))))
            solid(line,stroke,opacity*alpha(el,"stroke-opacity"))
        expected.append((shape.name,kind,el.text if kind=="text" else None))
        count+=1
    with TemporaryDirectory(prefix=".vs-native-",dir=output.parent) as tmp:
        staged=Path(tmp)/"out.pptx";prs.save(staged)
        with ZipFile(staged) as z:
            if any(p.startswith("ppt/media/") for p in z.namelist()):raise ValueError("Unexpected embedded media")
            root=ET.fromstring(z.read("ppt/slides/slide1.xml"))
            tree=root.find(".//"+P+"spTree");objects=[e for e in tree if e.tag in {P+"sp",P+"cxnSp"}]
            observed=[(e.find(".//"+P+"cNvPr").get("name"),"".join(t.text or "" for t in e.iter(A+"t")) or None) for e in objects]
            if observed!=[(name,label) for name,_,label in expected] or len(list(root.iter(A+"gradFill")))!=grad_count or len(list(root.iter(P+"cxnSp")))!=connector_count:
                raise ValueError("Native drawing audit failed")
        if sha256(source.read_bytes()).digest()!=before:raise ValueError("Source changed")
        os.link(staged,output)
    return {"output":str(output),"native_objects":count,"editable_text_boxes":text_count,
            "native_gradients":grad_count,"native_connectors":connector_count,"embedded_media":0,
            "human_review_required":True}
