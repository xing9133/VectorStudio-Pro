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


    def test_high_resolution_cropped_coverage_matches_full_reference(self):
        from copy import deepcopy
        import numpy as np
        from PIL import Image,ImageDraw
        from xml.etree import ElementTree as ET
        from vectorstudio.svg_document import render
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"large.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="2048" height="2048" viewBox="0 0 2048 2048"><path id="p" fill="#336699" d="M 100.25 100.75 L 220.5 100.75 L 220.5 220.25 L 100.25 220.25 Z M 130 130 L 130 160 L 160 160 L 160 130 Z"/><circle id="c" cx="180" cy="160" r="25" fill="#ff0000"/></svg>')
            doc=SVGDocument(p);state=xml(doc.root)
            points=[(80,80),(180,80),(180,240),(80,240)]
            result=mask_candidates(doc,points)
            self.assertEqual(result["cropped_renders"],1)
            self.assertEqual(result["skipped_large_canvas"],1)
            self.assertLess(result["rendered_pixels"],20000)
            isolated=ET.Element(doc.root.tag,dict(doc.root.attrib))
            isolated.append(deepcopy(doc.nodes["p"]))
            alpha=np.asarray(render(isolated).getchannel("A"))
            mask=Image.new("L",(2048,2048));ImageDraw.Draw(mask).polygon(points,fill=255)
            total=int(alpha.sum(dtype=np.uint64));over=int(alpha[np.asarray(mask)>0].sum(dtype=np.uint64))
            self.assertEqual(result["rows"][0]["outside_alpha_sum"],total-over)
            self.assertEqual(result["rows"][0]["coverage"],over/total)
            self.assertEqual(xml(doc.root),state)
