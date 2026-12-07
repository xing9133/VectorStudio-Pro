"""Real region-first trace of fixed corpus objects, no whole image retrace."""
import argparse,json,os
from pathlib import Path
from PIL import Image
from vectorstudio.cell_engine import LocalCellRuntime
from vectorstudio.fusion import sha
from vectorstudio.region_first import trace_region,save_result
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.scientific_objects import export_selection
from vectorstudio.semantic_regions import reviewed

def main():
    p=argparse.ArgumentParser();p.add_argument("--sample",required=True);p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    here=Path(__file__).parent
    sample=next(r for r in json.loads((here/"real_sci_corpus.json").read_text()) if r["id"]==a.sample)
    ann=next(r for r in json.loads((here/"corpus_object_regions.json").read_text()) if r["id"]==a.sample)
    raw=a.input/"publisher-image.bin"
    if sha(raw)!=sample["sha256"]:raise ValueError("Source changed")
    with Image.open(raw) as im:source=im.convert("RGBA")
    if list(source.size)!=sample["dimensions"]:raise ValueError("Source size changed")
    runtime=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
    out=a.output;out.mkdir();report={"sample":sample,"manual_contours":True,"semantic_completeness_verified":False,"objects":[]}
    for r,mask,box in reviewed(ann["regions"],source.size):
        # Leave a little margin around the target; clipping follows the actual
        # fixed reviewed binary polygon, never the entire bounding rectangle.
        x,y,X,Y=box;x=max(0,x-3);y=max(0,y-3);X=min(source.width,X+3);Y=min(source.height,Y+3);box=(x,y,X,Y)
        case=out/r["id"];case.mkdir()
        row={"id":r["id"],"label":r["label"]}
        try:
            result=trace_region(source,box,runtime=runtime,mask=mask[y:Y,x:X])
            result["reference"].save(case/"reference.png");result["preview"].save(case/"preview.png")
            path=save_result(result,case/"object.svg",confirmed=True)
            d=SVGDocument(path);state=xml(d.root);key=result["report"]["group_id"]
            d.move_many([key],3,0)
            if not d.undo() or xml(d.root)!=state:raise ValueError("Move undo failed")
            export_selection(d,[key],case/"standalone.svg")
            row.update(result["report"],status="pass",move_undo=True,standalone_export=True)
        except Exception as exc:row.update(status="failed",reason=str(exc)[:500])
        report["objects"].append(row)
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("REGION_FIRST_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if all(r["status"]=="pass" for r in report["objects"]) else 1
if __name__=="__main__":raise SystemExit(main())
