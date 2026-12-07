"""Actual archived SAM local object export diagnostics; rejected objects stay counted."""
import argparse,json
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import subprocess
import numpy as np
from PIL import Image
from vectorstudio.pptx_clip import materialize
from vectorstudio.pptx_export import export,preflight,LocalOOXML
from vectorstudio.svg_document import render,white
from vectorstudio._free_svg.validate_vector_svg import audit_svg

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--checkout",type=Path,required=True);p.add_argument("--python",type=Path,required=True);a=p.parse_args()
    out=a.output;out.mkdir();runtime=LocalOOXML(a.checkout,a.python)
    files=sorted(a.input.glob("*/object.svg"))
    if len(files)!=3:raise ValueError("Expected three actual local objects per archived sample")
    report={"objects":[],"semantic_completeness_verified":False}
    for src in files:
        case=out/src.parent.name;case.mkdir();row={"id":src.parent.name,"normalization":"failed","native_pptx":"not_tested"}
        try:
            data,info=materialize(src)
            row.update(normalization="pass",clip_report=info)
            normalized=case/"normalized.svg";normalized.write_bytes(data)
            row["audit"]=audit_svg(normalized,strict_ids=True,allow_raster=False)["status"]
            from vectorstudio.pptx_gradient import prepare_geometry
            transport,_=prepare_geometry(data,info.get("gradient_specs",{}))
            row["preflight"]=preflight(transport)
            if row["audit"]!="PASS":raise ValueError("Native SVG audit failed")
            ppt=case/"object.pptx";facts=export(src,ppt,runtime);row["pptx_audit"]=facts
            with ZipFile(ppt) as z:
                if any(n.startswith("ppt/media/") for n in z.namelist()):raise ValueError("Embedded media")
            row["native_pptx"]="pass"
            ref=white(render(ET.parse(src).getroot()));W,H=ref.size
            subprocess.run(["soffice","-env:UserInstallation="+(case.resolve()/"lo").as_uri(),"--headless","--convert-to","pdf","--outdir",str(case),str(ppt)],check=True,capture_output=True,timeout=90)
            subprocess.run(["pdftoppm","-singlefile","-png","-scale-to-x",str(W),"-scale-to-y",str(H),str(case/"object.pdf"),str(case/"office")],check=True,capture_output=True,timeout=30)
            with Image.open(case/"office.png") as im:observed=np.asarray(im.convert("RGB"),dtype=np.int16)
            expected=np.asarray(ref,dtype=np.int16)
            if observed.shape!=expected.shape:raise ValueError("Office render size mismatch")
            row["office_rgb_mae"]=float(np.abs(expected-observed).mean());row["office_visual_gate"]=row["office_rgb_mae"]<8
        except Exception as exc:row["reason"]=str(exc)[:500]
        report["objects"].append(row)
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    report["accepted"]=sum(r.get("office_visual_gate") is True for r in report["objects"])
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("CLIPPED_PPTX_RESULT",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report["accepted"]==len(files) else 1
if __name__=="__main__":raise SystemExit(main())
