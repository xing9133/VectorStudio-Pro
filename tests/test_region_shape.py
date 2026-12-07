import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image,ImageDraw
from vectorstudio.region_shape import suggest_shape,insert_shape
from vectorstudio.svg_document import SVGDocument,xml

class ShapeTests(unittest.TestCase):
    def test_native_fits(self):
        for kind,bounds in (("rect",(20,25,79,64)),("ellipse",(20,25,79,64)),("circle",(25,25,64,64))):
            im=Image.new("RGBA",(100,100),"white");d=ImageDraw.Draw(im)
            (d.rectangle if kind=="rect" else d.ellipse)(bounds,fill="#227799")
            q=suggest_shape(im,(10,10,90,90))
            self.assertEqual(q["kind"],kind);self.assertGreaterEqual(q["mask_iou"],.94)
            with TemporaryDirectory() as tmp:
                p=Path(tmp)/"base.svg";p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect id="bg" width="100" height="100" fill="#ffffff"/></svg>')
                doc=SVGDocument(p);state=xml(doc.root)
                with self.assertRaises(ValueError):insert_shape(doc,im,q)
                key=insert_shape(doc,im,q,confirmed=True)
                self.assertTrue(doc.nodes[key].tag.endswith("}"+kind))
                self.assertTrue(doc.undo());self.assertEqual(xml(doc.root),state)
    def test_reject_multicolor_and_multiple(self):
        im=Image.new("RGBA",(100,100),"white");d=ImageDraw.Draw(im)
        d.rectangle((20,20,70,70),fill="#336699");d.rectangle((35,35,55,55),fill="#cc4444")
        with self.assertRaises(ValueError):suggest_shape(im,(10,10,90,90))
        d.rectangle((35,35,55,55),fill="#336699");d.rectangle((75,75,85,85),fill="#336699")
        with self.assertRaises(ValueError):suggest_shape(im,(10,10,90,90))
