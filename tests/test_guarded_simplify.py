from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import unittest
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.guarded_simplify import simplify
from vectorstudio.spatial_paths import polygons

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80"><path id="p" fill="#008855" d="M 10 10 L 20 10 L 30 10 L 40 10 L 50 10 L 50 20 L 50 30 L 50 40 L 10 40 L 10 30 L 10 20 Z M 20 20 L 20 30 L 30 30 L 30 20 Z"/><path id="tiny" fill="#111111" d="M 70 20 L 71 20 L 71 21 L 70 21 Z"/></svg>'

class SimplifyTests(unittest.TestCase):
    def test_ring_and_small_object_preservation_and_undo(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"src.svg";p.write_text(SVG)
            d=SVGDocument(p);before=d.preview().tobytes();state=xml(d.root)
            result=d.simplify_polygons()
            self.assertGreater(result["removed_nodes"],0)
            self.assertEqual(d.preview().tobytes(),before)
            self.assertEqual(len(polygons(d.nodes["p"].get("d"))),2)
            self.assertEqual(d.preview().getpixel((25,25))[3],0)
            self.assertEqual(d.nodes["tiny"].get("d"),"M 70 20 L 71 20 L 71 21 L 70 21 Z")
            d.undo();self.assertEqual(xml(d.root),state)
            d.lock("p");state=xml(d.root)
            with self.assertRaises(ValueError):d.simplify_polygons(["p"])
            self.assertEqual(xml(d.root),state)

    def test_reference_protected(self):
        root=ET.fromstring(SVG.replace("</svg>",'<use href="#p"/></svg>'))
        self.assertEqual(simplify(root)["paths_changed"],0)
        with self.assertRaises(ValueError):simplify(root,tolerance=1)
