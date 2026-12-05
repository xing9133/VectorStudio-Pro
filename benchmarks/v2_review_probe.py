"""Sample fixed geometry pixels before/after approved OCR restoration."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib, io, json, unicodedata
from xml.etree import ElementTree as ET
from PIL import Image
import numpy as np
import resvg_py
from vectorstudio import ocr

parser=argparse.ArgumentParser(description=__doc__)
for flag in ("corpus","free-checkout","free-home","free-python"):
    parser.add_argument("--"+flag,type=Path,required=True)
config=parser.parse_args()
samples=config.corpus
suite={
 "mechanism-04.png":{"inhibitory_bar":(242,166),"pink_module":(550,149),"pale_membrane":(290,103),"layer_over_membrane":(289,146)},
 "mechanism-01.png":{"right_arrow_tip":(241,145),"outside_arrow":(241,150)},
 "cell-04.png":{"vesicle_hole":(388,129),"vesicle_ring":(383,122),"nucleus":(204,145)},
 "pathway-04.png":{"return_line":(409,275),"line_outside":(409,281)},
 "hospital_zh-01.png":{"banner":(96,50),"middle_node":(276,128)},
}
runtime=ocr.LocalRuntime(config.free_checkout,config.free_home,config.free_python)
truth={m["file"]:m for m in json.loads((samples/"manifest.json").read_text())}
normal=lambda s:"".join(unicodedata.normalize("NFC",s).casefold().split())
def rgb(img):
    x=Image.new("RGBA",img.size,"white")
    x.alpha_composite(img.convert("RGBA"))
    return np.asarray(x.convert("RGB"),dtype=np.int16)

results=[]
for filename, probes in suite.items():
    src=samples/filename
    refs=truth[filename]["labels"]
    with TemporaryDirectory(prefix="vectorstudio-fidelity-") as tmp:
        tmp=Path(tmp); review=tmp/"review.json"; svg=tmp/"result.svg"
        ocr.detect(src,review,runtime)
        d=ocr._json(review)
        exact=len(set(map(normal, refs))&{normal(x["content"]) for x in d["text_elements"]})
        # Manual review maps observed positions only. No hallucinated labels for missed candidates.
        for row in d["text_elements"]:
            x=sum(a for a,b in row["ocr_polygon"])/4
            y=sum(b for a,b in row["ocr_polygon"])/4
            if filename.startswith("cell"):
                centers=[(136,278),(248,190),(462,237)]
            else:
                centers=[(109,145+9*(int(filename[-6:-4])-1)),(319,145+9*(int(filename[-6:-4])-1)),(529,145+9*(int(filename[-6:-4])-1))]
            dist=[(x-a)**2+(y-b)**2 for a,b in centers]
            i=dist.index(min(dist))
            if dist[i]<55**2 and not any(refs[i]==r["content"] and r["approved"] for r in d["text_elements"]):
                row.update(approved=True,content=refs[i])
        ocr._write_json(review,d)
        stats=ocr.apply(src,review,svg,runtime)
        tree=ET.parse(svg)
        labels=[e.text for e in tree.iter(ocr.SVG+"text")]
        assert sorted(labels)==sorted(refs), (filename, labels, refs)
        assert not list(tree.iter(ocr.SVG+"image"))
        assert hashlib.sha256(src.read_bytes()).hexdigest()==truth[filename]["sha256"]
        with Image.open(src) as one, Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(svg)))) as two:
            a,b=rgb(one),rgb(two)
        assert a.shape==b.shape
        rows={}
        for key,(x,y) in probes.items():
            old,new=a[y,x].tolist(),b[y,x].tolist()
            rows[key]={"before":old,"after":new,
                       "within_24":max(abs(i-j) for i,j in zip(old,new))<=24}
        results.append({"case":filename,"labels_expected":refs,"ocr_exact":exact,"live_labels":labels,
                        "geometry_probes":rows,"mae":float(np.abs(a-b).mean()),
                        "source_unchanged":True,"raster_nodes":0})
print(json.dumps(results,ensure_ascii=False,indent=2))
