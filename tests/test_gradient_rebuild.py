import tempfile
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
from vectorstudio.svg_document import SVGDocument,render,xml,NS

S="{"+NS+"}"
def fixture():
    root=ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="100" viewBox="0 0 240 100"><rect id="bg" width="240" height="100" fill="#ffffff"/></svg>')
    for i in range(10):
        c=round(40+(i+.5)*180/10)
        ET.SubElement(root,S+"rect",{"id":f"b{i}","x":str(20+i*20),"y":"20","width":"20","height":"60","fill":"#%02x%02x%02x"%(c,c,c)})
    return root

def reference():
    return render(ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="100" viewBox="0 0 240 100"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#282828"/><stop offset="1" stop-color="#dcdcdc"/></linearGradient></defs><rect width="240" height="100" fill="#ffffff"/><rect x="20" y="20" width="200" height="60" fill="url(#g)"/></svg>'))

class GradientTests(unittest.TestCase):
    def test_merge_bands_real_renderer_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bands.svg";p.write_bytes(xml(fixture()));doc=SVGDocument(p);before=xml(doc.root)
            keys=[f"b{i}" for i in range(10)]
            result=doc.reconstruct_gradient(keys,reference())
            self.assertEqual(result["kind"],"linear")
            self.assertEqual(result["bands_before"],10)
            self.assertLess(result["vertices_after"],result["vertices_before"])
            self.assertLess(result["source_mae_after"],result["source_mae_before"])
            self.assertTrue(result["outside_pixels_equal"])
            self.assertEqual(len(list(doc.root.iter(S+"linearGradient"))),1)
            out=Path(tmp)/"new.svg";doc.export(out)
            doc.undo();self.assertEqual(xml(doc.root),before)
            doc.lock("b0");locked=xml(doc.root)
            with self.assertRaises(ValueError):doc.reconstruct_gradient(keys,reference())
            self.assertEqual(xml(doc.root),locked)
    def test_nonconsecutive_or_textured_reference_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bands.svg";p.write_bytes(xml(fixture()));doc=SVGDocument(p);before=xml(doc.root)
            with self.assertRaises(ValueError):doc.reconstruct_gradient(["b0","b2","b3"],reference())
            from PIL import ImageDraw
            ref=reference();d=ImageDraw.Draw(ref)
            for x in range(20,220,4):d.rectangle((x,20,x+1,79),fill="black")
            with self.assertRaises(ValueError):doc.reconstruct_gradient([f"b{i}" for i in range(10)],ref)
            self.assertEqual(xml(doc.root),before)
