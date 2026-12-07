import tempfile,unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from vectorstudio.pptx_clip import materialize
from vectorstudio.pptx_export import preflight
from vectorstudio.svg_document import render

BASE='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="120" viewBox="0 0 160 120"><defs><clipPath id="c" clipPathUnits="userSpaceOnUse"><path d="M10 10H70V50H10Z M10 50H50V80H10Z"/></clipPath></defs><g transform="translate(20 10)" clip-path="url(#c)"><rect id="red" x="0" y="0" width="100" height="100" fill="#bb4433"/><path id="blue" d="M20 20H40V60H20Z" fill="#336699"/></g><text id="t" x="10" y="110" font-size="10">ATP</text></svg>'
class ClipTests(unittest.TestCase):
    def test_native_polygon_clip_exact_and_text_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"original.svg";p.write_text(BASE)
            data,report=materialize(p)
            self.assertTrue(report["materialized"])
            self.assertEqual(report["changed_shapes"],2)
            self.assertNotIn(b'clip-path=',data)
            self.assertEqual(render(ET.fromstring(data)).tobytes(),render(ET.fromstring(BASE)).tobytes())
            self.assertEqual(preflight(data)["text"],["ATP"])
            self.assertEqual(p.read_text(),BASE)
    def test_reject_complex_paint_and_unsupported_arc(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"original.svg"
            for data in (BASE.replace('fill="#bb4433"','fill="#bb4433" stroke="#222222"'),BASE.replace('M20 20H40V60H20Z','M20 20 A10 10 0 0 1 40 20 L40 60 L20 60Z')):
                p.write_text(data)
                with self.assertRaises(ValueError):materialize(p)
                self.assertEqual(p.read_text(),data)

    def test_closed_bezier_inside_clip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"original.svg"
            raw=BASE.replace("M20 20H40V60H20Z","M20 20 C20 15 40 15 40 20 L40 40 L20 40Z")
            p.write_text(raw)
            data,report=materialize(p)
            self.assertTrue(report["materialized"])
            self.assertIn(b"C ",data)
            self.assertEqual(render(ET.fromstring(data)).tobytes(),render(ET.fromstring(raw)).tobytes())
