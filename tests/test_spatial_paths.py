from pathlib import Path
import tempfile
import unittest
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.spatial_paths import polygons,split

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><path id="p" fill="#336699" stroke="none" fill-rule="nonzero" d="M 10,10 L 50,10 L 50,50 L 10,50 Z M 20,20 L 20,40 L 40,40 L 40,20 Z M 120,20 L 150,20 L 150,50 L 120,50 Z"/><path id="q" fill="#ff0000" d="M 126 25 L 140 25 L 140 35 L 126 35 Z"/></svg>'

class SpatialTests(unittest.TestCase):
    def test_split_preserves_hole_and_pixels_and_move_only_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            doc=SVGDocument(p);before=doc.preview();original=xml(doc.root)
            report=doc.split_spatial(region=(110,10,160,60))
            self.assertEqual(report["split_paths"],1)
            self.assertEqual(len(report["region_ids"]),2)
            self.assertEqual(before.tobytes(),doc.preview().tobytes())
            self.assertEqual(doc.preview().getpixel((30,30))[3],0)
            split_state=xml(doc.root)
            doc.move_many(report["region_ids"],0,20)
            self.assertEqual(doc.preview().getpixel((130,26))[3],0)
            self.assertEqual(doc.preview().getpixel((130,46))[:3],(255,0,0))
            self.assertEqual(doc.preview().getpixel((15,15)),before.getpixel((15,15)))
            doc.undo();self.assertEqual(xml(doc.root),split_state)
            doc.undo();self.assertEqual(xml(doc.root),original)
            self.assertEqual(p.read_text(),SVG)

    def test_referenced_and_stroked_paths_are_not_split(self):
        import xml.etree.ElementTree as ET
        root=ET.fromstring(SVG.replace('stroke="none"','stroke="#000000"'))
        before=ET.tostring(root)
        self.assertEqual(split(root)["split_paths"],0)
        self.assertEqual(ET.tostring(root),before)
        self.assertIsNone(polygons("M0 0 C1 2 3 4 5 6 Z"))

    def test_recovered_graphics_wrapper_and_whole_primitives(self):
        fixture=SVG.replace('<path id="p"', '<g id="vs-graphics-layer" data-name="Graphics"><path id="p"').replace('</svg>', '<line id="arrow" x1="126" y1="36" x2="142" y2="36" stroke="#123456"/><line id="cross" x1="80" y1="55" x2="140" y2="55" stroke="#123456"/><rect id="shape" x="122" y="42" width="8" height="8" fill="#008855"/></g><text id="label" x="30" y="105" font-size="14">native</text></svg>')
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"wrapped.svg";p.write_text(fixture)
            doc=SVGDocument(p);before=doc.preview();state=xml(doc.root)
            report=doc.split_spatial(region=(110,10,160,60))
            self.assertEqual(report["split_paths"],1)
            self.assertEqual(report["native_primitives"],2)
            self.assertEqual(report["crossing_primitives"],1)
            self.assertIn("arrow",report["region_ids"]);self.assertIn("shape",report["region_ids"])
            self.assertNotIn("cross",report["region_ids"]);self.assertNotIn("label",report["region_ids"])
            self.assertEqual(before.tobytes(),doc.preview().tobytes())
            doc.move_many(report["region_ids"],dx=0,dy=20)
            self.assertEqual(doc.preview().getpixel((126,64))[:3],(0,136,85))
            self.assertTrue(doc.undo());self.assertTrue(doc.undo());self.assertEqual(xml(doc.root),state)
