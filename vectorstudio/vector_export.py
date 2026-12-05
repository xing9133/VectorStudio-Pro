"""Self-contained SVG and audited vector PDF exports via a prepared Inkscape."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unicodedata

from .svg_document import SVGDocument,tag
from ._free_svg.validate_vector_svg import audit_svg

def inspect(source):
    doc=SVGDocument(source)
    labels=[ "".join(n.itertext()) for n in doc.root.iter() if tag(n)=="text" and "".join(n.itertext()).strip()]
    tags=Counter(tag(n) for n in doc.root.iter())
    return doc,{"live_text_nodes":len(labels),"labels":labels,"paths":tags["path"],
                "gradients":tags["linearGradient"]+tags["radialGradient"],"raster_nodes":tags["image"]}

def check_output(output,suffix):
    output=Path(output)
    if output.suffix.lower()!=suffix or output.exists() or output.is_symlink():
        raise ValueError("Choose a new "+suffix+" file; no overwrite")
    if not output.parent.is_dir():raise ValueError("Output directory missing")
    return output

def illustrator_svg(source,output):
    output=check_output(output,".svg");source=Path(source)
    before=sha256(source.read_bytes()).digest()
    doc,info=inspect(source)
    # Preserve actual SVG content and IDs, not an Illustrator native .ai wrapper.
    with TemporaryDirectory(prefix=".vs-svg-",dir=output.parent) as tmp:
        staged=Path(tmp)/"artwork.svg";doc.export(staged)
        if sha256(source.read_bytes()).digest()!=before:raise ValueError("Source changed")
        os.link(staged,output)
    return {**info,"output":str(output),"format":"illustrator-compatible-svg","illustrator_app_verified":False}

def audit_pdf(path,expected_labels=()):
    from pypdf import PdfReader
    from pypdf.generic import ContentStream
    reader=PdfReader(path,strict=True)
    if reader.is_encrypted or len(reader.pages)!=1:
        raise ValueError("Expected one unencrypted PDF page")
    page=reader.pages[0]
    visited=set();paths=0;text_ops=0;shadings=0
    def check(obj,resources,depth=0):
        nonlocal paths,text_ops,shadings
        if depth>24:raise ValueError("PDF resource nesting limit")
        if obj is not None:
            stream=ContentStream(obj,reader)
            for _,op in stream.operations:
                if op==b"INLINE IMAGE":raise ValueError("PDF contains inline raster image")
                if op in {b"m",b"l",b"c",b"v",b"y",b"re"}:paths+=1
                if op in {b"Tj",b"TJ",b"'",b'"'}:text_ops+=1
                if op==b"sh":shadings+=1
        resources=resources.get_object() if resources else {}
        objects=resources.get("/XObject",{})
        objects=objects.get_object() if objects else {}
        for _,ref in objects.items():
            key=(getattr(ref,"idnum",None),getattr(ref,"generation",None)) if hasattr(ref,"idnum") else id(ref)
            if key in visited:continue
            visited.add(key)
            child=ref.get_object()
            if child.get("/Subtype")=="/Image":raise ValueError("PDF contains raster XObject")
            if child.get("/Subtype")=="/Form":check(child,child.get("/Resources",resources),depth+1)
        # Inspect pattern and soft-mask forms too: reject unsupported raster hiding.
        for category in ("/Pattern","/ExtGState"):
            group=resources.get(category,{})
            group=group.get_object() if group else {}
            for ref in group.values():
                child=ref.get_object()
                if category=="/Pattern" and child.get("/PatternType")==1:
                    check(child,child.get("/Resources",{}),depth+1)
                if category=="/ExtGState":
                    mask=child.get("/SMask")
                    if mask and mask!="/None":
                        mask=mask.get_object();form=mask.get("/G")
                        if form:
                            form=form.get_object();check(form,form.get("/Resources",{}),depth+1)
    check(page.get_contents(),page.get("/Resources",{}))
    if not (paths or text_ops or shadings):raise ValueError("No vector or text drawing operators")
    norm=lambda s:"".join(unicodedata.normalize("NFC",s).split())
    extracted=norm(page.extract_text() or "")
    missing=[label for label in expected_labels if norm(label) not in extracted]
    if missing:
        raise ValueError("PDF text extraction could not verify "+str(len(missing))+" source labels; check fonts or retain SVG")
    return {"pages":1,"vector_path_operators":paths,"text_operators":text_ops,"shading_operators":shadings,
            "raster_images":0,"verified_source_labels":len(expected_labels),
            "width_pt":float(page.mediabox.width),"height_pt":float(page.mediabox.height)}

def pdf(source,output,inkscape=None):
    source=Path(source);output=check_output(output,".pdf")
    before=sha256(source.read_bytes()).digest()
    doc,info=inspect(source)
    binary=Path(inkscape or shutil.which("inkscape") or "").expanduser().absolute()
    if not binary.is_file():raise ValueError("Install Inkscape or select its executable")
    with TemporaryDirectory(prefix=".vs-pdf-",dir=output.parent) as tmp:
        folder=Path(tmp);svg=folder/"source.svg";result=folder/"vector.pdf"
        doc.export(svg)
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","HOME","USERPROFILE","TEMP","TMP","LANG","LC_ALL","APPDATA","LOCALAPPDATA"}}
        call=subprocess.run([str(binary),str(svg),"--export-area-page","--export-type=pdf",
                             "--export-filename="+str(result)],cwd=folder,env=env,
                            stdin=subprocess.DEVNULL,capture_output=True,timeout=120)
        if call.returncode or not result.is_file() or result.stat().st_size>128*1024*1024:
            raise RuntimeError("Inkscape PDF export failed or exceeded size limit")
        facts=audit_pdf(result,info["labels"])
        _,_,w,h=doc.viewbox
        if abs(facts["width_pt"]/facts["height_pt"]-w/h)>0.005:
            raise ValueError("PDF page ratio differs from SVG")
        if sha256(source.read_bytes()).digest()!=before:raise ValueError("Source changed")
        os.link(result,output)
    return {**facts,"output":str(output),"format":"vector-pdf","human_review_required":True}


def main(argv=None):
    import argparse
    import json
    import sys
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--format",required=True,choices=["illustrator-svg","pdf","standard-pptx","complex-pptx","native-ai"])
    p.add_argument("--input-kind",choices=["diagram"],required=True)
    p.add_argument("--inkscape",type=Path)
    p.add_argument("--cell-checkout",type=Path)
    p.add_argument("--cell-python",type=Path)
    args=p.parse_args(argv)
    try:
        if args.format=="illustrator-svg":result=illustrator_svg(args.source,args.output)
        elif args.format=="pdf":result=pdf(args.source,args.output,args.inkscape)
        elif args.format=="standard-pptx":
            from .pptx_standard import export
            result=export(args.source,args.output)
        elif args.format=="native-ai":
            from .illustrator_native import export
            result=export(args.source,args.output)
        else:
            from .pptx_export import export,LocalOOXML
            if not args.cell_checkout or not args.cell_python:raise ValueError("Provide the prepared cell_su7 runtime")
            result=export(args.source,args.output,LocalOOXML(args.cell_checkout,args.cell_python))
    except Exception as exc:
        print(f"Export refused: {exc}",file=sys.stderr)
        return 1
    print(json.dumps(result,ensure_ascii=False))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
