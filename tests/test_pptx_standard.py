from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from vectorstudio.pptx_standard import export
from vectorstudio.pptx_export import A,P,Unsupported

SVG='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 240"><defs><linearGradient id="g"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff" stop-opacity=".5"/></linearGradient></defs><rect id="a" x="20" y="20" width="150" height="80" fill="url(#g)"/><circle cx="250" cy="60" r="30" fill="#008855" fill-opacity=".7"/><line x1="40" y1="130" x2="300" y2="130" stroke="#222222" stroke-width="2"/><text x="40" y="190" font-size="18">NF-κB</text></svg>'

class NativeStandardTests(unittest.TestCase):
    def test_actual_powerpoint_native_gradient_and_text(self):
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"in.svg";out=Path(tmp)/"out.pptx";src.write_text(SVG,encoding="utf-8")
            result=export(src,out)
            self.assertEqual(result["native_objects"],4)
            self.assertEqual(result["native_gradients"],1)
            self.assertEqual(result["native_connectors"],1)
            self.assertEqual(result["editable_text_boxes"],1)
            self.assertEqual(Presentation(out).slides[0].shapes[-1].text,"NF-κB")
            with ZipFile(out) as z:
                root=ET.fromstring(z.read("ppt/slides/slide1.xml"))
                self.assertEqual(len(list(root.iter(A+"gradFill"))),1)
                self.assertEqual([a.get("val") for a in root.iter(A+"alpha") if a.get("val")=="50000"],["50000"])
                self.assertFalse(any(n.startswith("ppt/media/") for n in z.namelist()))
            self.assertEqual(src.read_text(encoding="utf-8"),SVG)
            with self.assertRaises(ValueError):export(src,out)

    def test_unsupported_no_flattening(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"in.svg";out=Path(tmp)/"out.pptx"
            src.write_text(SVG.replace('<rect id="a"','<rect transform="rotate(20)" id="a"'),encoding="utf-8")
            with self.assertRaises(Unsupported):export(src,out)
            self.assertFalse(out.exists())
