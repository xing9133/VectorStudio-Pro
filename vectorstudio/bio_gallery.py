"""Generate actual component contact sheet for visual review, not a publication certification."""
import argparse,json
from pathlib import Path
from .svg_document import SVGDocument,xml
from .bio_components import DEFAULTS,insert,describe

def build(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    order=list(DEFAULTS)
    doc=SVGDocument.blank(1200,((len(order)+2)//3)*250)
    keys=[]
    for i,kind in enumerate(order):
        x=200+(i%3)*400;y=115+(i//3)*250
        key=insert(doc,kind,{},(x,y));keys.append(key)
        doc.add_text(kind,x-90,y+112,size=20,color="#334155")
    data=xml(doc.root);(output/"native-components.svg").write_bytes(data)
    doc.preview().save(output/"native-components.png")
    reopened=SVGDocument(output/"native-components.svg")
    records=[]
    for key in keys:
        kind,params=describe(reopened.nodes[key])
        records.append({"kind":kind,"editable_children":len(reopened.nodes[key]),"params":params})
    result={"components":records,"contains_raster_image":b"<image" in data,"review":"Actual rendered contact sheet for human scientific and visual review; not journal acceptance."}
    (output/"component-report.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args(argv);print(json.dumps(build(a.output)));return 0
if __name__=="__main__":raise SystemExit(main())
