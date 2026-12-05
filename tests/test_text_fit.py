from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
from vectorstudio.text_fit import calibrate,fonts,S
from vectorstudio.svg_document import render,white

class TypographyTests(unittest.TestCase):
    def test_no_fonts_preserves_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.svg";p.write_text("unchanged")
            self.assertFalse(calibrate(None,p,[],available={})["applied"])
            self.assertEqual(p.read_text(),"unchanged")

    def test_real_renderer_guard_and_exact_label(self):
        available=fonts()
        if not available:self.skipTest("No known bold font installed")
        family=next(iter(available))
        xml=f'<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect width="160" height="100" fill="white"/><text id="ocr-001" x="35" y="50" font-family="{family}" font-size="18" font-weight="bold" fill="#222222">NF-κB</text></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"src.png";svg=p/"out.svg"
            white(render(ET.fromstring(xml))).save(src)
            svg.write_text(xml.replace('x="35" y="50"','x="37" y="53"').replace('font-size="18"','font-size="14"'),encoding="utf-8")
            report=calibrate(src,svg,[{"id":"ocr-001","ocr_polygon":[[30,30],[105,30],[105,55],[30,55]]}],available)
            self.assertEqual(ET.parse(svg).find(".//"+S+"text").text,"NF-κB")
            if report["applied"]:self.assertLess(report["after_mae"],report["before_mae"])
            else:self.assertIn("No measured",report["reason"])


class HighResolutionTypographyTests(unittest.TestCase):
    def test_exact_2048_canvas_and_normal_weight(self):
        from unittest.mock import patch
        from PIL import Image
        from vectorstudio.text_fit import mae
        import numpy as np
        self.assertEqual(mae(np.array([[[0,0,0]]],np.uint8),np.array([[[255,255,255]]],np.uint8)),255.)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"source.png";svg=p/"candidate.svg"
            desired='<svg xmlns="http://www.w3.org/2000/svg" width="2048" height="2048" viewBox="0 0 2048 2048"><rect width="2048" height="2048" fill="white"/><text id="ocr-001" x="50" y="100" font-family="Arial" font-size="50" fill="#111111">ETV4</text></svg>'
            white(render(ET.fromstring(desired))).save(src)
            svg.write_text(desired.replace('x="50" y="100"','x="53" y="102"'),encoding="utf-8")
            row={"id":"ocr-001","ocr_polygon":[[45,45],[200,45],[200,110],[45,110]]}
            # Deterministically exercise the large-canvas and normal-weight gate;
            # actual font search is separately covered by existing renderer test.
            with patch("vectorstudio.text_fit.fit_label",return_value=({"x":"50","y":"100"},(40,40,210,115))) as fitter:
                r=calibrate(src,svg,[row],available={"Arial":Path("unused-fixture.ttf")})
                fitter.assert_called_once()
            self.assertTrue(r["applied"])
            self.assertEqual(r["after_mae"],0.)
            self.assertEqual(ET.parse(svg).find(".//"+S+"text").text,"ETV4")
