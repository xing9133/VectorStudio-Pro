"""Generate and exercise original controlled graphic fixtures through native export."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
from PIL import Image
import resvg_py

from vectorstudio import ocr, pptx_export as ppt
from vectorstudio.engine import trace_diagram

W, H = 720, 420
INK="#203553"
PAL=["#c8e4fc","#d9eddc","#f8d7de","#f7e4b2","#dbd6ef","#eaf4fa"]
ET.register_namespace("",ppt.SVG.strip("{}"))


class Diagram:
    def __init__(self,name):
        self.name=name
        self.root=ET.Element(ppt.SVG+"svg", {"viewBox":f"0 0 {W} {H}","width":str(W),"height":str(H)})
        self.labels=[]
        self.probes={}
        self.shape("rect",x=0,y=0,width=W,height=H,fill="#fafcff")

    def shape(self,tag,**props):
        props={k.replace("_","-"):str(v) for k,v in props.items()}
        return ET.SubElement(self.root,ppt.SVG+tag,props)

    def text(self,x,y,content,*,size=18,weight="normal",color=INK):
        e=self.shape("text",x=x,y=y,font_family="DejaVu Sans",font_size=size,
                         fill=color,font_weight=weight)
        e.text=content
        self.labels.append(content)

    def card(self,x,y,w,h,title,k):
        self.shape("rect",x=x,y=y,width=w,height=h,rx=14,fill=PAL[k],
                   stroke=INK,stroke_width=2)
        self.text(x+12,y+h//2+6,title)

    def horizontal(self,x0,x1,y,name,mode="arrow"):
        self.shape("line",x1=x0,x2=x1,y1=y,y2=y,stroke=INK,stroke_width=4,fill="none")
        if mode=="inhibition":
            self.shape("line",x1=x1,x2=x1,y1=y-10,y2=y+10,
                       stroke=INK,stroke_width=4,fill="none")
            self.probes[name]=(x1,y-7)
            self.probes[name+"_outside"]=(x1,y-15)
        else:
            sign=1 if x1>x0 else -1
            self.shape("polygon",points=f"{x1},{y} {x1-sign*13},{y-8} {x1-sign*13},{y+8}",fill=INK)
            self.probes[name]=(x1-sign*4,y)
            self.probes[name+"_outside"]=(x1-sign*4,y-12)

    def write(self,directory):
        p=directory/(self.name+".svg")
        ET.ElementTree(self.root).write(p,encoding="utf-8",xml_declaration=True)
        return p


def build():
    m=Diagram("sci_mechanism")
    m.text(24,37,"Synthetic signal model",size=25,weight="bold")
    m.shape("ellipse",cx=361,cy=214,rx=301,ry=141,fill=PAL[5],stroke="#407399",stroke_width=4)
    m.shape("ellipse",cx=377,cy=155,rx=114,ry=57,fill="#dcecf7",stroke="#688eb2",stroke_width=2)
    m.shape("path",d="M260 278 H465 V340 H260 Z M286 296 V320 H439 V296 Z",
            fill="#80bcb3",fill_rule="nonzero")
    m.probes.update(ring=(269,310),hole=(310,316),nucleus=(368,107))
    for x,y,w,h,title,j in [(80,158,125,52,"Input A",0),(280,151,152,56,"NF-κB",1),
                            (515,157,131,56,"Ca²⁺",2),(99,255,101,49,"Block B",3),
                            (516,257,126,56,"Output",4)]:
        m.card(x,y,w,h,title,j)
    m.horizontal(211,271,179,"signal_right")
    m.horizontal(438,507,181,"target_right")
    m.horizontal(507,476,285,"signal_left")
    m.horizontal(206,249,278,"inhibit","inhibition")
    m.shape("path",d="M560 238 C 548 230 488 248 429 211",fill="none",stroke="#437879",stroke_width=4)
    m.text(25,391,"Diagram only; not experimental data.",size=15)

    g=Diagram("graphical_abstract")
    g.text(23,41,"From input to readout",size=27,weight="bold")
    for x,title,k in [(24,"Input",0),(252,"Process",1),(480,"Output",2)]:
        g.shape("rect",x=x,y=80,width=210,height=286,rx=13,fill=PAL[k],stroke=INK,stroke_width=2)
        g.text(x+13,115,title,size=22,weight="bold")
    for x,y,rad in [(92,204,23),(138,180,18),(156,235,25),(114,274,16)]:
        g.shape("circle",cx=x,cy=y,r=rad,fill="#568ab6",fill_opacity=".7")
    g.shape("path",d="M282 267 C312 152 367 153 432 267 C388 292 323 310 282 267 Z",
            fill="#4ea79e",stroke="#356a6a",stroke_width=2)
    g.shape("circle",cx=375,cy=236,r=33,fill="#fff2bb",fill_opacity=".63")
    g.probes.update(layer=(379,227),body=(330,264),panel=(420,313))
    values=[54,73,91]
    for j,h in enumerate(values):
        y=287-h
        g.shape("rect",x=521+j*48,y=y,width=31,height=h,fill=["#6599be","#5c9c80","#b86a84"][j])
    g.shape("path",d="M505 288 H664 M505 288 V169",fill="none",stroke=INK,stroke_width=3)
    g.horizontal(219,264,208,"step_one")
    g.horizontal(449,490,208,"step_two")
    g.text(505,332,"Illustration",size=16)

    route=Diagram("technical_roadmap")
    route.text(24,38,"Technical roadmap",size=25,weight="bold")
    for x,y,title,col in [(35,102,"Acquire",0),(265,102,"Preprocess",1),(502,102,"Inspect",2),
                          (35,249,"Archive",4),(265,249,"Validate",3),(502,249,"Reconstruct",0)]:
        route.card(x,y,173,62,title,col)
    route.horizontal(212,257,133,"a_to_b")
    route.horizontal(442,493,133,"b_to_c")
    route.horizontal(493,442,280,"f_to_e")
    route.horizontal(257,213,280,"e_to_d")
    route.shape("path",d="M589 168 V237",fill="none",stroke=INK,stroke_width=4)
    route.shape("polygon",points="589,242 581,229 597,229",fill=INK)
    route.probes.update(down_arrow=(589,238),down_outside=(599,236))
    route.shape("path",d="M351 314 V355 H121 V318",fill="none",stroke="#467ba3",stroke_width=3)
    route.shape("polygon",points="121,317 112,331 130,331",fill="#467ba3")
    route.text(220,385,"Review loop",size=18)
    route.probes.update(loop=(221,355),loop_outside=(221,365))
    return [m,g,route]


def raster(svg):
    return resvg_py.svg_to_bytes(svg_path=str(svg))


def read_rgb(bytestr):
    with Image.open(io.BytesIO(bytestr)) as image:
        return np.asarray(image.convert("RGB"),dtype=np.int16)


def editable_labels(path):
    with ZipFile(path) as z:
        slide=ET.fromstring(z.read("ppt/slides/slide1.xml"))
    return [e.text for e in slide.iter(ppt.A+"t")]


def independent_render(args, out):
    subprocess.run([args.soffice,f"-env:UserInstallation={(args.out/'lo').as_uri()}",
         "--headless","--convert-to","pdf","--outdir",args.out,out],check=True,
         capture_output=True,timeout=35)
    base=args.out/(out.stem+"-render")
    subprocess.run([args.pdftoppm,"-singlefile","-png","-scale-to-x",str(W),
                   "-scale-to-y",str(H),args.out/(out.stem+".pdf"),base],
                   check=True,capture_output=True,timeout=20)
    return read_rgb(base.with_suffix(".png").read_bytes())


def geometry_probe_deltas(f, original, compared):
    return {name:int(np.abs(original[y,x]-compared[y,x]).max())
            for name,(x,y) in f.probes.items()}


def assess_raster_path(args, f, runtime, png, original):
    traced=args.out/(f.name+"-traced.svg")
    trace_diagram(png,traced)
    reconstructed={}
    path=args.out/(f.name+"-traced.pptx")
    try:
        reconstructed.update(ppt.export(traced,path,runtime))
    except (ValueError,OSError) as exc:
        reconstructed["rejected"]=str(exc).splitlines()[0]
    else:
        reconstructed.pop("output",None)
        rendered=independent_render(args,path)
        reconstructed["png_to_pptx_render_mae"]=round(float(np.abs(original-rendered).mean()),3)
        reconstructed["png_to_pptx_probe_delta"]=geometry_probe_deltas(f,original,rendered)
    reconstructed["png_to_svg_mae"]=round(float(np.abs(original-read_rgb(raster(traced))).mean()),3)
    if args.free_checkout:
        runner=ocr.LocalRuntime(args.free_checkout,args.free_home,args.free_python)
        draft=args.out/(f.name+"-review.json")
        detected=args.out/(f.name+"-reviewed.svg")
        ocr.detect(png,draft,runner)
        review=ocr._json(draft)
        seen=set()
        # Approve only exact, expected text: this does not simulate correction of missed text.
        for row in review["text_elements"]:
            label=row["content"]
            if label in f.labels and label not in seen:
                row["approved"]=True
                seen.add(label)
        study={"candidates":len(review["text_elements"]),"exact_approved":sorted(seen),
               "expected_count":len(f.labels)}
        ocr._write_json(draft,review)
        try:
            ocr.apply(png,draft,detected,runner)
            result=args.out/(f.name+"-reviewed.pptx")
            facts=ppt.export(detected,result,runtime)
            labels=editable_labels(result)
            assert set(labels)==seen
            assert len(labels)==len(seen)
            study["native_labels"]=labels
            study["native_objects"]=facts["native_objects"]
            rendered=independent_render(args,result)
            study["png_to_reviewed_pptx_mae"]=round(float(np.abs(original-rendered).mean()),3)
            study["png_to_reviewed_pptx_probe_delta"]=geometry_probe_deltas(f,original,rendered)
        except (ValueError,RuntimeError,OSError) as exc:
            study["rejected"]=str(exc).splitlines()[0]
        reconstructed["ocr_exact_only_probe"]=study
    return reconstructed


def run_suite(args):
    args.out.mkdir()
    runtime=ppt.LocalOOXML(args.cell_checkout,args.cell_python)
    fixtures=build()
    # One extra complexity probe intentionally uses an unsupported gradient.
    results=[]
    for f in fixtures:
        svg=f.write(args.out)
        original_bytes=svg.read_bytes()
        png=args.out/(f.name+".png")
        png.write_bytes(raster(svg))
        src=read_rgb(png.read_bytes())
        out=args.out/(f.name+".pptx")
        facts=ppt.export(svg,out,runtime)
        labels=editable_labels(out)
        if labels!=f.labels or facts["embedded_media"]:
            raise RuntimeError("editable text or absence of bitmap contract failed")
        r=independent_render(args,out)
        errors=np.abs(src-r)
        probes=[{"name":key,"point":[x,y],"source":src[y,x].tolist(),
                 "pptx_render":r[y,x].tolist(),"delta":int(errors[y,x].max())}
                for key,(x,y) in f.probes.items()]
        reconstruction=assess_raster_path(args,f,runtime,png,src)
        assert svg.read_bytes()==original_bytes
        results.append({"category":f.name,"svg_sha256":hashlib.sha256(original_bytes).hexdigest(),
                        "native_objects":facts["native_objects"],"native_labels":labels,
                        "rgb_mae_svg_to_pptx":round(float(errors.mean()),3),
                        "pixels_delta_gt32_pct":round(float((errors.max(axis=2)>32).mean()*100),3),
                        "probes":probes,"raw_raster_reconstruction":reconstruction})
    svg=fixtures[1].write(args.out)
    data=svg.read_text(encoding="utf-8").replace("<rect",'''<defs><linearGradient id="gradient"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#ace"/></linearGradient></defs><rect''',1).replace('fill="#fafcff"','fill="url(#gradient)"',1)
    stress=args.out/"graphical-abstract-gradient.svg"
    stress.write_text(data,encoding="utf-8")
    not_created=args.out/"gradient.pptx"
    try:
        ppt.export(stress,not_created,runtime)
    except ppt.Unsupported as exc:
        assert stress.read_text(encoding="utf-8")==data and not not_created.exists()
        results.append({"category":"graphical_abstract_gradient","rejected":str(exc)})
    else:
        raise RuntimeError("gradient fixture was silently exported")
    (args.out/"results.json").write_text(json.dumps(results,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(results,ensure_ascii=False,indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ("out","cell-checkout","cell-python"):
        parser.add_argument("--"+flag,required=True,type=Path)
    for flag in ("free-checkout","free-home","free-python"):
        parser.add_argument("--"+flag,type=Path)
    parser.add_argument("--soffice",default="soffice")
    parser.add_argument("--pdftoppm",default="pdftoppm")
    args=parser.parse_args()
    args.out=args.out.absolute()
    checks=[args.free_checkout,args.free_home,args.free_python]
    if any(checks) and not all(checks):
        parser.error("pass all three Free-Svg parameters to run OCR")
    run_suite(args)


if __name__=="__main__":
    main()
