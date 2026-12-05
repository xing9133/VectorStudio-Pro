import math
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import unittest
from unittest.mock import patch
from PIL import Image
import numpy as np
from vectorstudio.curve_fit import fit_span,fit_ring,fit
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.path_nodes import parse_path

class CurveTests(unittest.TestCase):
    def test_fit_smooth_ring_and_preserve_small_polygon(self):
        points=[(100+30*math.cos(2*math.pi*i/96),100+30*math.sin(2*math.pi*i/96)) for i in range(96)]
        result=fit_ring(points,.6)
        self.assertIsNotNone(result)
        path,cost,curves,_=result
        self.assertLess(cost,len(points));self.assertGreater(curves,0)
        self.assertTrue(any(k=="C" for k,_ in parse_path(path)))
        self.assertIsNone(fit_ring([(0,0),(1,0),(1,1),(0,1)],.6))
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"a.svg"
            data="M "+" L ".join(f"{x:.6f} {y:.6f}" for x,y in points)+" Z"
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" viewBox="0 0 400 400"><rect width="400" height="400" fill="#ffffff"/><path id="p" d="{data}" fill="#224466"/><path id="tiny" fill="#000000" d="M 10 10 L 11 10 L 11 11 L 10 11 Z"/></svg>'
            p.write_text(svg);doc=SVGDocument(p);before=xml(doc.root)
            report=doc.fit_curves(["p"],tolerance=.1)
            self.assertGreater(report["cubic_segments"],0)
            self.assertLessEqual(report["rgba_mae"],.15)
            self.assertIn("C ",doc.nodes["p"].get("d"))
            self.assertEqual(doc.nodes["tiny"].get("d"),"M 10 10 L 11 10 L 11 11 L 10 11 Z")
            self.assertTrue(any(v[-1]=="handle" for v in doc.path_points("p")))
            doc.undo();self.assertEqual(xml(doc.root),before)
            doc.lock("p")
            with self.assertRaises(ValueError):doc.fit_curves(["p"])

    def test_error_gate_rolls_back_without_weakening_limit(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"a.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect id="p" width="100" height="100" fill="#ffffff"/></svg>')
            doc=SVGDocument(p);before=xml(doc.root)
            # Simulate a future approximation that changes the actual document.
            def bad(root,**kwargs):
                root.find("{http://www.w3.org/2000/svg}rect").set("fill","#000000")
                return {}
            with patch("vectorstudio.curve_fit.fit",side_effect=bad):
                with self.assertRaisesRegex(ValueError,"exceeds visual error budget"):
                    doc.fit_curves(["p"])
            self.assertEqual(xml(doc.root),before)

    def test_sharp_corner_not_fitted_as_single_span(self):
        pts=[(i,0) for i in range(10)]+[(9,i) for i in range(1,10)]
        self.assertIsNone(fit_span(pts,.35))
        root=ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg"/>')
        with self.assertRaises(ValueError):fit(root,tolerance=1)
