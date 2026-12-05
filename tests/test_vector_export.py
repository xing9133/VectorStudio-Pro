from pathlib import Path
import tempfile
import unittest
import os
import shutil
import subprocess
import io
import numpy as np
from PIL import Image
from vectorstudio.vector_export import illustrator_svg,pdf,audit_pdf
from vectorstudio.svg_document import SVGDocument,white

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="300" height="180" viewBox="0 0 300 180"><defs><linearGradient id="g"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/></linearGradient></defs><rect x="0" y="0" width="300" height="180" fill="white"/><rect x="15" y="15" width="130" height="80" fill="url(#g)"/><path d="M180 20 H280 V100 H180 Z M200 40 V80 H260 V40 Z" fill="#008855"/><text x="30" y="145" font-size="18" font-family="DejaVu Sans">NF-κB</text></svg>'

class ExportTests(unittest.TestCase):
    def test_illustrator_compatible_svg_keeps_real_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"src.svg";out=Path(tmp)/"out.svg";src.write_text(SVG,encoding="utf-8")
            result=illustrator_svg(src,out)
            self.assertEqual(result["live_text_nodes"],1)
            self.assertEqual(result["gradients"],1)
            self.assertFalse(result["illustrator_app_verified"])
            self.assertEqual(white(SVGDocument(src).preview()).tobytes(),white(SVGDocument(out).preview()).tobytes())
            with self.assertRaises(ValueError):illustrator_svg(src,out)
            self.assertEqual(src.read_text(encoding="utf-8"),SVG)

    @unittest.skipUnless(os.environ.get("VECTORSTUDIO_PDF_TEST")=="1","requires Inkscape and Poppler")
    def test_real_pdf_vector_text_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"src.svg";out=p/"out.pdf";src.write_text(SVG,encoding="utf-8")
            result=pdf(src,out)
            self.assertEqual(result["raster_images"],0)
            self.assertEqual(result["verified_source_labels"],1)
            self.assertGreater(result["vector_path_operators"],0)
            subprocess.run(["pdftoppm","-singlefile","-png","-scale-to-x","300","-scale-to-y","180",str(out),str(p/"render")],check=True,timeout=30)
            with Image.open(p/"render.png") as im:
                a=np.asarray(im.convert("RGB"),dtype=np.int16)
            b=np.asarray(white(SVGDocument(src).preview()),dtype=np.int16)
            self.assertLess(float(np.abs(a-b).mean()),8)
            # An independently produced raster PDF must be rejected.
            Image.new("RGB",(80,60),"blue").save(p/"raster.pdf","PDF")
            with self.assertRaises(ValueError):audit_pdf(p/"raster.pdf")
