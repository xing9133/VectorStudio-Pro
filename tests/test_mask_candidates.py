from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.mask_candidates import mask_candidates

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="120" height="100" viewBox="0 0 120 100"><rect id="a" x="15" y="15" width="10" height="10" fill="#336699"/><rect id="b" x="20" y="20" width="50" height="20" fill="#999999"/><rect id="outside" x="75" y="75" width="10" height="10"/><circle id="locked" cx="25" cy="25" r="4" data-vs-locked="1"/></svg>'

class MaskTests(unittest.TestCase):
    def test_polygon_overlap_selection_without_mutation(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG);d=SVGDocument(p)
            state=xml(d.root)
            result=mask_candidates(d,[(5,5),(60,5),(5,65)])
            self.assertEqual(result["whole"],["a"])
            self.assertEqual({r["id"] for r in result["rows"]},{"a","b"})
            b=next(r for r in result["rows"] if r["id"]=="b")
            self.assertGreater(b["coverage"],0);self.assertLess(b["coverage"],.8)
            self.assertFalse(b["whole"]);self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):mask_candidates(d,[(0,0),(1,1)])
