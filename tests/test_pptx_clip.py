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

    def test_axis_aligned_butt_line_is_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg"
            raw=BASE.replace('<path id="blue" d="M20 20H40V60H20Z" fill="#336699"/>','<line id="blue" x1="5" y1="30.5" x2="85" y2="30.5" fill="none" stroke="#336699" stroke-width="1"/>')
            p.write_text(raw)
            data,report=materialize(p)
            self.assertEqual(report["outlined_lines"],1)
            self.assertEqual(render(ET.fromstring(raw)).tobytes(),render(ET.fromstring(data)).tobytes())
            self.assertEqual(preflight(data)["svg_objects"],3)
            p.write_text(raw.replace('stroke-width="1"','stroke-width="1" stroke-linecap="round"'))
            with self.assertRaises(ValueError):materialize(p)

    def test_clipped_gradient_fixed_svg_and_native_transport(self):
        from vectorstudio.pptx_gradient import prepare_geometry
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg"
            raw=BASE.replace('<defs>','<defs><linearGradient id="grad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#123456"/><stop offset="1" stop-color="#ABCDEF"/></linearGradient>').replace('fill="#bb4433"','fill="url(#grad)"')
            p.write_text(raw);data,report=materialize(p)
            self.assertEqual(render(ET.fromstring(raw)).tobytes(),render(ET.fromstring(data)).tobytes())
            self.assertEqual(len(report["gradient_specs"]),1)
            transport,spec=prepare_geometry(data,report["gradient_specs"])
            self.assertEqual(preflight(transport)["svg_objects"],3)
            self.assertEqual(spec[0]["angle"],90)
            self.assertEqual(p.read_text(),raw)
