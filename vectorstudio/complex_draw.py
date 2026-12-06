"""Local complex composition CLI. Explicit asset downloads only."""
import argparse,json
from pathlib import Path
from .complex_scene import loads,dumps
from .complex_examples import example
from .complex_layout import build
from .asset_library import Library
from .ai_asset_first import plan
from .svg_document import SVGDocument

def render(spec,folder,library=None,*,asset_first=True,download=False):
    folder=Path(folder)
    if folder.exists():raise FileExistsError(folder)
    retrieval=None
    if asset_first:
        library=library or Library()
        scene,retrieval=plan(spec["scene"],library,download=download)
        spec={**spec,"scene":scene}
    doc,report=build(spec,library)
    from .composition_quality import audit
    report["quality"]=audit(spec,doc,report)
    if report["assets"]:
        from .asset_style import audit as style_audit
        report["asset_style"]=style_audit(library,report["assets"])
    if retrieval is not None:report["asset_retrieval"]=retrieval
    folder.mkdir(parents=True,exist_ok=False)
    path=folder/"drawing.svg";doc.export(path)
    doc.preview().save(folder/"preview.png")
    reopened=SVGDocument(path)
    report["pixel_exact_reopen"]=reopened.preview().tobytes()==doc.preview().tobytes()
    (folder/"composition.json").write_text(dumps(spec),encoding="utf-8")
    (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("example");a.add_argument("--output",type=Path,required=True)
    a=sub.add_parser("render");a.add_argument("spec",type=Path);a.add_argument("--output",type=Path,required=True);a.add_argument("--library",type=Path);a.add_argument("--native-only",action="store_true");a.add_argument("--catalog-download",action="store_true")
    a=p.parse_args(argv)
    if a.command=="example":
        with a.output.open("x",encoding="utf-8") as f:f.write(dumps(example()))
        return 0
    with a.spec.open("rb") as f:spec=loads(f.read(256*1024+1))
    report=render(spec,a.output,Library(a.library) if a.library else None,asset_first=not a.native_only,download=a.catalog_download)
    print(json.dumps({"regions":len(report["regions"]),"nodes":len(report["nodes"]),"edges":len(report["edges"]),"routed":sum(e["routed"] for e in report["edges"]),"warnings":report["warnings"],"quality":report["quality"]["counts"],"pixel_exact_reopen":report["pixel_exact_reopen"]}))
    return 0
if __name__=="__main__":raise SystemExit(main())
