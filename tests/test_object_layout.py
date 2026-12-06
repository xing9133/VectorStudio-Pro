import unittest,tempfile
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.object_layout import boxes
FIXTURE='<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220" viewBox="0 0 400 220"><rect id="a" x="30" y="40" width="30" height="30" fill="red"/><rect id="b" x="130" y="75" width="60" height="30" fill="blue"/><rect id="c" x="310" y="100" width="40" height="30" fill="green"/></svg>'
class LayoutTests(unittest.TestCase):
    def test_equal_gaps_alignment_and_atomic_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"x.svg";p.write_text(FIXTURE);d=SVGDocument(p);original=xml(d.root);keys=["a","b","c"]
            d.layout_objects(keys,"distribute_x")
            b=[v for _,v in boxes(d,keys)]
            self.assertAlmostEqual(b[1][0]-b[0][2],b[2][0]-b[1][2],delta=1)
            self.assertEqual(len(d.history),1);self.assertEqual(b[0][0],30);self.assertEqual(b[2][2],350)
            d.layout_objects(keys,"top");b=[v for _,v in boxes(d,keys)]
            self.assertEqual([v[1] for v in b],[40,40,40])
            self.assertEqual([v[2]-v[0] for v in b],[30,60,40])
            d.undo();d.undo();self.assertEqual(xml(d.root),original)
    def test_locked_and_insufficient_objects_no_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"x.svg";p.write_text(FIXTURE);d=SVGDocument(p);d.lock("b");state=xml(d.root)
            with self.assertRaises(ValueError):d.layout_objects(["a","b"],"left")
            with self.assertRaises(ValueError):d.layout_objects(["a","c"],"distribute_x")
            self.assertEqual(xml(d.root),state)
