"""V3.5.9 acceptance scenes: explicit examples, not fabricated experiment results."""
import argparse,json
from pathlib import Path
from .ai_templates import mechanism,workflow,graphical_abstract
from .ai_scene import dumps
from .ai_layout import build
from .ai_patch import revision,apply
from .svg_document import SVGDocument,tag
from .bio_components import describe
from .vector_export import illustrator_svg

def examples():
    scene=mechanism("Illustrative signaling mechanism","? Regulator A -| Transporter B\n? Transporter B -> Lipid efflux")
    scene["nodes"][0].update(kind="phosphoprotein",params={"label":"Regulator A"})
    scene["nodes"][1].update(kind="concept",params={"label":"Transporter B"})
    scene["nodes"][2].update(kind="concept",params={"label":"Lipid efflux"})
    return {
      "mechanism":scene,
      "workflow":workflow("Example experimental workflow",["Sample preparation","Cell culture","Intervention","Readout","Statistical analysis"]),
      "graphical-abstract":graphical_abstract("Illustrative graphical abstract",
        {"kind":"microglia_pro","label":"Cell context"},
        {"kind":"mitochondrion_pro","label":"Organelle process"},
        {"kind":"concept","label":"Outcome to verify"}),
    }
def run(folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    report={}
    for name,scene in examples().items():
        sub=folder/name;sub.mkdir()
        doc,facts=build(scene)
        path=sub/"drawing.svg";doc.export(path)
        doc.preview().save(sub/"preview.png")
        (sub/"scene.json").write_text(dumps(scene),encoding="utf-8")
        reopened=SVGDocument(path)
        assert reopened.preview().tobytes()==doc.preview().tobytes()
        for n in scene["nodes"]:assert describe(reopened.nodes[facts["nodes"][n["id"]]])[0]==n["kind"]
        export=illustrator_svg(path,sub/"illustrator.svg")
        assert export["raster_nodes"]==0
        if any(w["code"]=="node_overlap" for w in facts["warnings"]):raise AssertionError("Overlapping scene nodes")
        report[name]={**facts,"editable_svg":export,"pixel_exact":True}
    original=examples()["mechanism"]
    patch={"base_revision":revision(original),"operations":[{"op":"palette","value":"cool"},{"op":"params","id":"n1","value":{"mod_count":2}}]}
    revised=apply(original,patch)
    assert original["nodes"][0]["params"].get("mod_count") is None
    doc,facts=build(revised);doc.export(folder/"mechanism-revised.svg");doc.preview().save(folder/"mechanism-revised.png")
    (folder/"revision.json").write_text(dumps(revised),encoding="utf-8")
    report["revision"]={"base":revision(original),"revised":revision(revised),"native_objects":len(doc.nodes)}
    (folder/"acceptance.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args(argv);print(json.dumps(run(a.output),ensure_ascii=True));return 0
if __name__=="__main__":raise SystemExit(main())
