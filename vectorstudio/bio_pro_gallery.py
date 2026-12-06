"""Actual native gradient cell comparison sheet and audited vector export."""
import argparse,json
from pathlib import Path
from .svg_document import SVGDocument,tag
from .bio_components import insert,describe
from .bio_palette import preset
from .vector_export import illustrator_svg,pdf
from .pptx_export import preflight,Unsupported

def build(folder,inkscape=None):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    doc=SVGDocument.blank(1200,900)
    doc.add_text("Native scientific cell illustrations",70,55,size=28)
    for x,label in ((200,"Basic"),(600,"Layered vector"),(1000,"Alternate palette")):
        doc.add_text(label,x-75,115,size=20)
    keys=[]
    for i,kind in enumerate(("microglia","astrocyte","macrophage")):
        y=235+i*250
        keys.append(insert(doc,kind,{},(200,y)))
        keys.append(insert(doc,kind+"_pro",{},(600,y)))
        keys.append(insert(doc,kind+"_pro",preset(kind+"_pro","cool"),(1000,y)))
        doc.add_text(kind,135,y+108,size=18)
    path=folder/"professional-cells.svg";doc.export(path)
    doc.preview().save(folder/"professional-cells.png")
    output=folder/"professional-cells-illustrator.svg"
    facts=illustrator_svg(path,output)
    reopened=SVGDocument(output)
    assert reopened.preview().tobytes()==doc.preview().tobytes()
    assert all(describe(reopened.nodes[k])==describe(doc.nodes[k]) for k in keys)
    result={"svg":facts,"pixel_exact":True,"component_instances":len(keys),"pptx_native_gradient_support":False}
    try:preflight(path.read_bytes())
    except Unsupported as exc:result["pptx_preflight_refusal"]=str(exc)
    else:raise AssertionError("Gradient scene unexpectedly passed unsupported complex PPTX preflight")
    if inkscape:result["pdf"]=pdf(path,folder/"professional-cells.pdf",inkscape)
    (folder/"report.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path);p.add_argument("--inkscape")
    a=p.parse_args(argv);print(json.dumps(build(a.output,a.inkscape)));return 0
if __name__=="__main__":raise SystemExit(main())
