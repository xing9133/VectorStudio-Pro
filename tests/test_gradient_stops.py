import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from vectorstudio.svg_document import SVGDocument,xml

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="220" height="100" viewBox="0 0 220 100"><defs><linearGradient id="g"><stop offset="0%" stop-color="#ff0000"/><stop offset="100%" stop-color="#0000ff"/></linearGradient></defs><rect id="a" x="10" y="10" width="90" height="80" fill="url(#g)"/><rect id="b" x="120" y="10" width="90" height="80" fill="url(#g)"/></svg>'

class GradientStopTests(unittest.TestCase):
    def test_shared_paint_copy_on_write_and_undo(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            doc=SVGDocument(p);before=doc.preview();state=xml(doc.root)
            doc.edit_gradient_stop("a",0,color="#00ff00",opacity=.8,offset=.1)
            after=doc.preview()
            self.assertNotEqual(before.crop((10,10,100,90)).tobytes(),after.crop((10,10,100,90)).tobytes())
            self.assertEqual(before.crop((120,10,210,90)).tobytes(),after.crop((120,10,210,90)).tobytes())
            self.assertEqual(doc.gradient_stops("a")[1][0],{"offset":.1,"color":"#00ff00","opacity":.8})
            self.assertEqual(doc.gradient_stops("b")[1][0]["color"],"#ff0000")
            self.assertNotEqual(doc.nodes["a"].get("fill"),doc.nodes["b"].get("fill"))
            doc.export(Path(tmp)/"output.svg")
            doc.undo();self.assertEqual(xml(doc.root),state)
            doc.lock("a")
            with self.assertRaises(ValueError):doc.edit_gradient_stop("a",0,color="#ffffff")
