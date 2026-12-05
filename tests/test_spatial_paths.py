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
