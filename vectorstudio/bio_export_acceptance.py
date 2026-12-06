"""Actual editable mechanism-sheet export acceptance (not journal approval)."""
import argparse,json
from pathlib import Path
from .svg_document import SVGDocument,xml,tag
from .bio_components import insert,describe
from .bio_links import insert as connect,is_link
from .vector_export import illustrator_svg,pdf
from .pptx_export import preflight,export as complex_export,LocalOOXML

def build(folder,*,inkscape=None,cell_checkout=None,cell_python=None):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    doc=SVGDocument.blank(1200,800)
    # Neutral example workflow: explicit graphical relationships are not
    # claimed as experimental results.
    doc.add_text("Illustrative cellular signaling layout",50,45,size=27)
    doc.add_text("Extracellular space",50,100,size=19)
    membrane=insert(doc,"bilayer_pro",{"length":165,"spacing":14},(151,185))
    membrane_right=insert(doc,"bilayer_pro",{"length":735,"spacing":14},(706,185))
    receptor=insert(doc,"receptor",{"height":115},(280,185))
    protein=insert(doc,"phosphoprotein",{"label":"Protein A"},(280,360))
    enzyme=insert(doc,"enzyme",{"label":"Enzyme B"},(580,360))
    product=insert(doc,"metabolite",{"label":"Metabolite C","width":165},(920,360))
    mito=insert(doc,"mitochondrion_pro",{},(880,595))
    for a,b,as_,bs_ in [(receptor,protein,"bottom","top"),(protein,enzyme,"right","left"),(enzyme,product,"right","left")]:
        connect(doc,a,b,start_side=as_,end_side=bs_)
    doc.add_text("Cytoplasm",50,280,size=19)
    doc.add_text("Mitochondrion",800,680,size=20)
    doc.add_text("Schematic only; arrows are illustrative, not experimental evidence.",50,760,size=17)
    src=folder/"mechanism-source.svg";doc.export(src)
    doc.preview().save(folder/"mechanism-preview.png")
    editable=folder/"mechanism-illustrator.svg"
    info=illustrator_svg(src,editable)
    reopened=SVGDocument(editable)
    keys=[membrane,membrane_right,receptor,protein,enzyme,product,mito]
    for k in keys:assert describe(reopened.nodes[k])==describe(doc.nodes[k])
    assert reopened.preview().tobytes()==doc.preview().tobytes()
    native=preflight(src.read_bytes())
    report={"editable_svg":info,"svg_reopen_pixel_exact":True,
            "parametric_components":len(keys),"dynamic_connectors":sum(is_link(n) for n in reopened.nodes.values()),
            "pptx_complex_preflight":native,"pptx_render_verified":False}
    if inkscape:report["vector_pdf"]=pdf(src,folder/"mechanism-vector.pdf",inkscape)
    if cell_checkout and cell_python:
        report["pptx_native"]=complex_export(src,folder/"mechanism-native.pptx",LocalOOXML(cell_checkout,cell_python))
        report["pptx_native_package_audited"]=True
    (folder/"export-report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--inkscape")
    p.add_argument("--cell-checkout")
    p.add_argument("--cell-python")
    a=p.parse_args(argv)
    print(json.dumps(build(a.output,inkscape=a.inkscape,cell_checkout=a.cell_checkout,cell_python=a.cell_python),ensure_ascii=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
