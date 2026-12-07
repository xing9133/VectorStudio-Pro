"""Strict SVG preflight and optional one-slide native PPTX export."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

PIN = "6397b07c446487b4c51f48e2f677b011246d6bd1"
SVG = "{http://www.w3.org/2000/svg}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
LEAVES = {"rect", "circle", "ellipse", "path", "line", "polyline", "polygon", "text"}
CONTAINERS = {"svg", "g", "defs", "clipPath", "title", "desc"}
GENERAL = {"id", "fill", "fill-rule", "fill-opacity", "stroke", "stroke-width",
           "stroke-opacity", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-miterlimit",
           "color", "opacity", "transform", "vector-effect", "clip-path"}
ATTRS = {
    "svg": {"viewBox", "width", "height", "version"},
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "circle": {"cx", "cy", "r"}, "ellipse": {"cx", "cy", "rx", "ry"},
    "line": {"x1", "x2", "y1", "y2"}, "path": {"d"},
    "polyline": {"points"}, "polygon": {"points"},
    "clipPath": {"clipPathUnits"},
    "text": {"x", "y", "font-family", "font-size", "font-style", "font-weight", "text-anchor"},
}
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?")
MAX_INPUT = 16 * 1024 * 1024


class Unsupported(ValueError):
    pass


def _number(value, name):
    if not NUMBER.fullmatch(value.strip()) or not math.isfinite(float(value)):
        raise Unsupported(f"{name} must be one finite unitless number")
    return float(value)


def _positive(value, name):
    n = _number(value, name)
    if n <= 0:
        raise Unsupported(f"{name} must be positive")
    return n


def _error(key, detail):
    raise Unsupported(f"{key}: {detail}. Keep the original SVG; nothing was flattened.")


def _read(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise Unsupported("SVG exceeds the 16 MiB input limit")
    return data


def preflight(data):
    """Reject SVG features the native output cannot preserve; never edits the SVG."""
    s = data.decode("utf-8-sig")
    if re.search(r"<!\s*(doctype|entity)\b", s, re.I) or "<?" in re.sub(
        r"^<\?xml\s+[^?]*\?>", "", s, count=1
    ):
        _error("XML", "DOCTYPE, entities and processing instructions are unsupported")
    root = ET.fromstring(s)
    if root.tag != SVG+"svg":
        _error("SVG", "a standard namespaced SVG root is required")
    raw = root.get("viewBox")
    if not raw:
        _error("canvas", "provide a finite viewBox")
    box = [_number(item, "viewBox") for item in re.split(r"[,\s]+", raw.strip())]
    if len(box) != 4 or min(box[2:]) <= 0:
        _error("canvas", "invalid viewBox")
    if not .075 <= box[3]/box[2] <= 4.2:
        _error("canvas", "slide aspect ratio is outside the supported range")
    if "width" in root.attrib or "height" in root.attrib:
        if not {"width", "height"} <= root.attrib.keys():
            _error("canvas", "set both dimensions or rely on viewBox alone")
        w = _positive(root.get("width"), "width")
        h = _positive(root.get("height"), "height")
        if not math.isclose(w/h, box[2]/box[3], rel_tol=1e-6):
            _error("canvas", "viewBox and viewport aspect ratios differ")
    clips, refs, labels, ids = set(), set(), [], set()
    count = 0

    def walk(el, ancestors=(), fill="black", clipped=False):
        nonlocal count
        tag = el.tag.removeprefix(SVG)
        if el.tag != SVG+tag or tag not in LEAVES | CONTAINERS:
            _error("unsupported SVG", f"<{tag}> cannot be preserved as native PPTX")
        if len(ancestors)>32 or tag=="svg" and ancestors:
            _error("nesting", "nested SVG viewports or excessive group nesting")
        if ancestors and ancestors[-1] in LEAVES | {"title", "desc"}:
            _error(tag, "nested drawing or text spans are unsupported")
        if "defs" in ancestors and tag not in {"clipPath", "rect", "path"}:
            _error(tag, "only redundant full-canvas clips may appear in defs")
        if ancestors and ancestors[-1]=="defs" and tag!="clipPath":
            _error(tag, "only clipPath is supported inside defs")
        if ancestors and ancestors[-1]=="clipPath" and (tag not in {"path","rect"} or len(el)):
            _error(tag, "invalid clip geometry")
        for key, value in el.attrib.items():
            if key.startswith("data-"):
                continue
            valid = GENERAL | ATTRS.get(tag,set())
            if key not in valid:
                _error(key, f"attribute is not supported on <{tag}>")
            if key == "clip-path":
                match = re.fullmatch(r"url\(#([\w.-]+)\)", value)
                if not match or clipped or tag not in LEAVES|{"g"} or "clipPath" in ancestors:
                    _error(key, "only simple references to a redundant full-canvas clip may qualify")
                refs.add(match[1])
                clipped=True
            elif re.search(r"url\s*\(", value, re.I):
                _error(key, "linked paint or external resource is unsupported")
        identity = el.get("id")
        if identity:
            if identity in ids:
                _error(identity,"duplicate SVG ID")
            ids.add(identity)
        fill = el.get("fill",fill).strip().lower()
        if fill=="inherit":
            _error("fill","explicit inherit is not supported")
        if el.get("fill-rule", "nonzero") != "nonzero":
            _error("fill-rule", "even-odd needs explicit visual normalization to nonzero winding")
        if el.get("stroke-dasharray","none")!="none":
            _error("stroke-dasharray","dashed strokes are not supported")
        if el.get("stroke-linecap","butt") not in {"butt","round","square"}:
            _error("stroke-linecap","unsupported stroke cap")
        if el.get("stroke-linejoin","miter") not in {"miter","round","bevel"}:
            _error("stroke-linejoin","unsupported stroke join")
        if not 1 <= _number(el.get("stroke-miterlimit","4"),"stroke-miterlimit") <= 100:
            _error("stroke-miterlimit","supported miter ratio is 1–100")
        opacity = _number(el.get("opacity","1"),"opacity")
        for key in ("fill-opacity","stroke-opacity"):
            if key in el.attrib and not 0 <= _number(el.get(key),key) <= 1:
                _error(key,"opacity must be between 0 and 1")
        if not 0<=opacity<=1 or ((tag in CONTAINERS or tag=="text") and opacity!=1):
            _error("opacity", "group blending or text transparency is not preserved")
        if el.get("vector-effect","none") not in {"none","non-scaling-stroke"}:
            _error("vector-effect","unsupported stroke behavior")
        if el.get("vector-effect")=="non-scaling-stroke" and (
            el.get("transform") or any(a.get("transform") for a in ancestry)
        ):
            _error("vector-effect","non-scaling stroke with a transform needs manual review")
        for key in ({"x","y","x1","y1","x2","y2","cx","cy","r","rx","ry",
                     "width","height","font-size","stroke-width"} & el.attrib.keys()):
            _number(el.get(key),key)
        if tag=="clipPath":
            if not identity or len(el)!=1 or el.get("clipPathUnits","userSpaceOnUse")!="userSpaceOnUse":
                _error("clipPath","only a redundant untransformed full-canvas clip may qualify")
            for a in [el, el[0]]:
                if set(a.attrib)-{"id","d","x","y","width","height","clipPathUnits"}:
                    _error("clipPath","only default rectangular clip geometry may qualify")
            clips.add(identity)
        if tag=="text":
            if clipped:
                _error("text","clipped live text is not preserved")
            if el.get("stroke","none")!="none" or el.get("fill-opacity","1") not in {"1","1.0"}:
                _error("text","stroked or translucent live text is not preserved")
            if not el.text or not el.text.strip() or any(c in el.text for c in "\r\n\t"):
                _error("text","use single nonempty text runs")
            if el.get("text-anchor","start") not in {"start","middle","end"}:
                _error("text-anchor","invalid text anchor")
            if el.get("font-style","normal") not in {"normal","italic"}:
                _error("font-style","only normal and italic are supported")
            if el.get("font-weight","normal") not in {"normal","bold","400","700"}:
                _error("font-weight","only regular and bold are supported")
            transforms=[a.get("transform","") for a in [*ancestry,el]]
            if any(t and not re.fullmatch(r"(?:\s*(?:translate|rotate)\([0-9.,+eE\s-]+\)\s*)+",t)
                   for t in transforms):
                _error("text transform","only rotation and translation are supported")
            if any(a.get("stroke","none")!="none" or a.get("fill-opacity","1") not in {"1","1.0"}
                   for a in ancestry):
                _error("text","inherited stroke or opacity is not preserved")
            labels.append(el.text)
        if tag in LEAVES and "clipPath" not in ancestors:
            count += 1
        if count>18000:
            _error("SVG","object limit exceeded")
        ancestry.append(el)
        try:
            for child in el:
                walk(child,ancestors+(tag,),fill,clipped)
        finally:
            ancestry.pop()

    ancestry = []
    walk(root)
    if not refs <= clips:
        _error("clip-path","unresolved clip reference")
    if not count:
        _error("SVG","no drawings or live text")
    return {"svg_objects":count,"text":labels,"canvas_clip_requires_backend_check":bool(refs)}


class LocalOOXML:
    """Run only the pinned local geometry and OOXML scripts, without cloud routes."""
    def __init__(self, checkout, python):
        checkout=Path(checkout).resolve(strict=True)
        self.python=Path(python).absolute()
        self.scripts=checkout/"plugins/cell_su7/skills/cell_su7/scripts"
        self.env={k:v for k,v in os.environ.items() if k in
                  {"PATH","HOME","SystemRoot","WINDIR","TMP","TEMP","LANG","LC_ALL"}}
        self.env.update(PYTHONDONTWRITEBYTECODE="1",PYTHONIOENCODING="utf-8",
                        OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
        if not self.python.is_file():
            raise ValueError("supply a prepared backend Python interpreter")
        if self.run(["git","-C",checkout,"rev-parse","HEAD"]).strip()!=PIN:
            raise ValueError(f"cell_su7 checkout must be pinned to {PIN}")
        if self.run(["git","-C",checkout,"status","--porcelain","--",
                     self.scripts,"requirements.lock"]).strip():
            raise ValueError("cell_su7 renderer or dependencies differ from the audited checkout")

    def run(self, args):
        result=subprocess.run(args,env=self.env,capture_output=True,text=True,encoding="utf-8",
                              errors="replace",timeout=130,stdin=subprocess.DEVNULL)
        if result.returncode:
            raise Unsupported((result.stderr or result.stdout or "local renderer failed")[-1800:])
        return result.stdout

    def prepare(self, svg, work):
        self.run([self.python,self.scripts/"prepare_geometry_cache.py","--input",svg,
                  "--output-dir",work,"--job-id","vectorstudio-pptx"])
        return json.loads((work/"geometry-cache.json").read_text(encoding="utf-8"))

    def render(self, work, output):
        self.run([self.python,self.scripts/"run_cell_ppt_ooxml.py","--geometry-cache",
                  work/"geometry-cache.json","--output-pptx",output])


def expected_objects(cache, preflight_report):
    """Pin the object's order and compound geometry before running OOXML."""
    atoms=cache["atoms"]
    if len(atoms) != preflight_report["svg_objects"]:
        _error("geometry coverage","some SVG drawings would disappear")
    appearance=[]
    for atom in atoms:
        if atom["kind"]=="text":
            text=atom["text"]
            if text["opacity"]!=100 or text["fontSize"]<=0:
                _error("text","text opacity or size is not preserved")
            appearance.append((atom["objectName"],text["contents"],0))
        else:
            paths=[s for s in atom["subpaths"] if len(s["points"])>=2]
            if not paths or not atom["paintParts"]:
                _error("geometry","empty path or paint")
            for i,paint in enumerate(atom["paintParts"]):
                if paint.get("filled") and any(not p.get("closed") for p in paths):
                    _error("fill","explicitly close painted subpaths; their implicit fill is lost otherwise")
                appearance.append((f"{atom['objectName']}_PAINT_{i:03d}",None,len(paths)))
    if [t for _,t,_ in appearance if t is not None]!=preflight_report["text"]:
        _error("text","coverage or order differs from the source")
    return appearance


def preserve_stroke_layout(path, destination, cache):
    """Restore audited native cap and join properties omitted by the renderer."""
    paints={f"{atom['objectName']}_PAINT_{i:03d}": paint
            for atom in cache["atoms"] if atom["kind"]=="path"
            for i,paint in enumerate(atom["paintParts"]) if paint.get("stroked")}
    if not paints:
        os.replace(path,destination)
        return 0
    slide="ppt/slides/slide1.xml"
    updated=set()
    with ZipFile(path) as source:
        root=ET.fromstring(source.read(slide))
        for shape in root.iter(P+"sp"):
            nv=shape.find(f"./{P}nvSpPr/{P}cNvPr")
            name=nv.get("name") if nv is not None else None
            if name not in paints:
                continue
            line=shape.find(f"./{P}spPr/{A}ln")
            if line is None or line.find(A+"solidFill") is None:
                raise ValueError("native stroke is missing")
            paint=paints[name]
            line.set("cap",{"butt":"flat","round":"rnd","square":"sq"}[paint["strokeCap"]])
            join=paint["strokeJoin"]
            for child in list(line):
                if child.tag in {A+"round",A+"bevel",A+"miter"}:
                    line.remove(child)
            props={"lim":str(round(float(paint["strokeMiterLimit"])*100000))} if join=="miter" else {}
            ET.SubElement(line,A+join,props)
            updated.add(name)
        if updated!=paints.keys():
            raise ValueError("one or more expected native strokes are missing")
        xml=ET.tostring(root,encoding="utf-8",xml_declaration=True)
        with ZipFile(destination,"w") as dest:
            for member in source.infolist():
                dest.writestr(member,xml if member.filename==slide else source.read(member))
    return len(updated)


def preserve_wide_text_layout(path, destination, cache):
    """Allow single-line CJK room in native text boxes without moving rotated anchors."""
    atoms={a["objectName"]:a["text"] for a in cache["atoms"] if a["kind"]=="text"
           and any(unicodedata.east_asian_width(c) in {"W","F"} for c in a["text"]["contents"])}
    if not atoms:
        os.replace(path,destination)
        return 0
    changed=0
    slide="ppt/slides/slide1.xml"
    with ZipFile(path) as source:
        root=ET.fromstring(source.read(slide))
        presentation=ET.fromstring(source.read("ppt/presentation.xml"))
        size=presentation.find(f"./{P}sldSz")
        if size is None:
            raise ValueError("missing presentation canvas size")
        slide_w,slide_h=(int(size.get(k)) for k in ("cx","cy"))
        for shape in root.iter(P+"sp"):
            nv=shape.find(f"./{P}nvSpPr/{P}cNvPr")
            key=nv.get("name") if nv is not None else None
            if key not in atoms:
                continue
            text=atoms[key]
            xfrm=shape.find(f"./{P}spPr/{A}xfrm")
            runs=list(shape.iter(A+"rPr"))
            # SVG converter uses one text run of uniform size.
            if xfrm is None or len(runs)!=1 or not runs[0].get("sz"):
                raise ValueError("could not verify the native wide-text box")
            dim=xfrm.find(A+"ext")
            pos=xfrm.find(A+"off")
            if dim is None or pos is None:
                raise ValueError("missing native wide-text bounds")
            units=sum(1.2 if unicodedata.east_asian_width(c) in {"W","F"} else .85
                      for c in text["contents"])
            font_size_emu=int(runs[0].get("sz"))*127
            old_width=int(dim.get("cx"))
            new_width=max(old_width,round((units+.2)*font_size_emu))
            delta=new_width-old_width
            anchor={"start":0.0,"middle":.5,"end":1.0}[text["textAnchor"]]
            shift=(.5-anchor)*delta
            r=math.radians(int(xfrm.get("rot","0"))/60000)
            cos,sin=math.cos(r),math.sin(r)
            height=int(dim.get("cy"))
            center_x=int(pos.get("x"))+old_width/2+cos*shift
            center_y=int(pos.get("y"))+height/2+sin*shift
            extent_x=(abs(cos)*new_width+abs(sin)*height)/2
            extent_y=(abs(sin)*new_width+abs(cos)*height)/2
            if (center_x-extent_x < -2 or center_x+extent_x > slide_w+2 or
                    center_y-extent_y < -2 or center_y+extent_y > slide_h+2):
                _error("wide text", "the editable text box may be clipped; reposition the label before export")
            if delta:
                pos.set("x",str(round(center_x-new_width/2)))
                pos.set("y",str(round(center_y-height/2)))
                dim.set("cx",str(new_width))
                changed+=1
        xml=ET.tostring(root,encoding="utf-8",xml_declaration=True)
        with ZipFile(destination,"w") as dest:
            for member in source.infolist():
                dest.writestr(member,xml if member.filename==slide else source.read(member))
    return changed


def audit_pptx(path, expected):
    with ZipFile(path) as z:
        members=z.namelist()
        if len(members)!=len(set(members)) or any(n.startswith("ppt/media/") for n in members):
            raise ValueError("PPTX package contains duplicated members or embedded media")
        slides=[n for n in members if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)]
        if len(slides)!=1:
            raise ValueError("expected exactly one slide")
        root=ET.fromstring(z.read(slides[0]))
    tree=root.find(f".//{P}spTree")
    if tree is None:
        raise ValueError("missing native shape tree")
    observed=[]
    for child in tree:
        if child.tag in {P+"nvGrpSpPr",P+"grpSpPr"}:
            continue
        if child.tag!=P+"sp":
            raise ValueError("unexpected non-native object")
        nv=child.find(f".//{P}cNvPr")
        if nv is None:
            raise ValueError("missing native object name")
        ts=[x.text or "" for x in child.iter(A+"t")]
        contours=sum(1 for _ in child.iter(A+"moveTo"))
        observed.append((nv.get("name"),"".join(ts) if ts else None,contours))
    if observed!=expected:
        raise ValueError("native object order, editable labels or compound geometry do not match")
    return {"native_objects":len(observed),"editable_text_boxes":sum(t is not None for _,t,_ in observed),
            "embedded_media":0}


def export(source, output, runtime):
    if output.suffix.lower()!=".pptx":
        raise ValueError("output must end in .pptx")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    original=_read(source)
    data=original;clip_report={"materialized":False}
    if b"clip-path" in original:
        from .pptx_clip import materialize
        try:data,clip_report=materialize(source)
        except (ValueError,RuntimeError,TypeError) as exc:
            # Existing pinned backend still handles its previously supported
            # redundant full-canvas clips. Never remove an unverified clip.
            clip_report["normalization_rejected"]=str(exc)[:300]
    from .pptx_gradient import prepare_geometry,restore
    data,gradient_specs=prepare_geometry(data,clip_report.get("gradient_specs",{}))
    info=preflight(data)
    with TemporaryDirectory(prefix=".vectorstudio-pptx-",dir=output.parent) as tmp:
        work=Path(tmp)
        svg,staged=work/"input.svg",work/"candidate.pptx"
        svg.write_bytes(data)
        cache=runtime.prepare(svg,work)
        expected=expected_objects(cache,info)
        native=work/"renderer.pptx"
        runtime.render(work,native)
        # Reject any non-native content before processing an upstream package.
        audit_pptx(native,expected)
        strokes=work/"with-stroke-style.pptx"
        restored_strokes=preserve_stroke_layout(native,strokes,cache)
        text_ready=work/"with-text-layout.pptx"
        widened=preserve_wide_text_layout(strokes,text_ready,cache)
        restored_gradients=restore(text_ready,staged,cache,gradient_specs)
        result=audit_pptx(staged,expected)
        result["native_gradients_restored"]=restored_gradients
        result["wide_text_boxes_adjusted"]=widened
        result["native_stroke_styles_restored"]=restored_strokes
        result["clip_materialization"]=clip_report
        if sha256(_read(source)).digest()!=sha256(original).digest():
            raise ValueError("source changed during export")
        os.link(staged,output)
    return {**result,"output":str(output)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="operation",required=True)
    for mode in ("check","export"):
        cmd=subs.add_parser(mode)
        cmd.add_argument("source",type=Path)
        cmd.add_argument("--input-kind",choices=["diagram"],required=True)
        if mode=="export":
            cmd.add_argument("output",type=Path)
            cmd.add_argument("--cell-checkout",type=Path,required=True)
            cmd.add_argument("--cell-python",type=Path,default=Path(sys.executable))
    args=parser.parse_args(argv)
    try:
        result=(preflight(_read(args.source)) if args.operation=="check" else
                export(args.source,args.output,LocalOOXML(args.cell_checkout,args.cell_python)))
    except (OSError,ValueError,RuntimeError,ET.ParseError,subprocess.TimeoutExpired,BadZipFile) as exc:
        print(f"VectorStudio PPTX: {exc}",file=sys.stderr)
        return 1
    print(json.dumps(result,ensure_ascii=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
