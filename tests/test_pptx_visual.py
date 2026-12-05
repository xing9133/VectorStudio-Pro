"""Independent LibreOffice/Poppler visual parity for an original standard-shape fixture."""
from pathlib import Path
import json
import os
import tempfile
import subprocess
import unittest

from PIL import Image
import numpy as np
from vectorstudio.svg_document import SVGDocument,white
from vectorstudio.pptx_standard import export
from vectorstudio.vector_export import audit_pdf

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="480" height="280" viewBox="0 0 480 280"><defs><linearGradient id="g"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/></linearGradient></defs><rect x="0" y="0" width="480" height="280" fill="white"/><rect x="25" y="25" width="180" height="90" fill="url(#g)"/><rect x="255" y="25" width="150" height="90" fill="#0066cc" fill-opacity=".5"/><circle cx="340" cy="175" r="30" fill="#009966"/><line x1="35" y1="175" x2="200" y2="175" stroke="#222222" stroke-width="3"/><text x="35" y="240" font-size="20" font-family="DejaVu Sans">NF-κB</text></svg>'

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_OFFICE_RENDER_TEST")=="1","requires LibreOffice and Poppler")
class StandardRenderTests(unittest.TestCase):
    def test_real_native_pptx_independent_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"src.svg";ppt=p/"slide.pptx";src.write_text(SVG,encoding="utf-8")
            facts=export(src,ppt)
            subprocess.run(["soffice","-env:UserInstallation="+(p/"lo").as_uri(),
                            "--headless","--convert-to","pdf","--outdir",str(p),str(ppt)],
                           check=True,timeout=90,capture_output=True)
            pdf=p/"slide.pdf"
            self.assertTrue(pdf.is_file())
            subprocess.run(["pdftoppm","-singlefile","-png","-scale-to-x","480","-scale-to-y","280",str(pdf),str(p/"out")],
                           check=True,timeout=30,capture_output=True)
            with Image.open(p/"out.png") as im:a=np.asarray(im.convert("RGB"),dtype=np.int16)
            b=np.asarray(white(SVGDocument(src).preview()),dtype=np.int16)
            self.assertEqual(a.shape,b.shape)
            mae=float(np.abs(a-b).mean())
            probes={"gradient_left":(50,65),"gradient_right":(180,65),"transparent":(300,65),
                    "circle":(340,175),"line":(100,175)}
            deltas={name:int(np.max(np.abs(a[y,x]-b[y,x]))) for name,(x,y) in probes.items()}
            report={"fixture":"original synthetic standard shapes","renderer":"LibreOffice + Poppler",
                    "rgb_mae":round(mae,4),"pixel_probe_max_channel_deltas":deltas,
                    "native_objects":facts["native_objects"],"native_gradients":facts["native_gradients"],
                    "editable_text_boxes":facts["editable_text_boxes"]}
            if os.environ.get("VECTORSTUDIO_EXPORT_REPORT"):
                Path(os.environ["VECTORSTUDIO_EXPORT_REPORT"]).write_text(json.dumps(report,indent=2),encoding="utf-8")
            print(json.dumps(report))
            self.assertLess(mae,8)
            self.assertLessEqual(max(deltas.values()),40)
