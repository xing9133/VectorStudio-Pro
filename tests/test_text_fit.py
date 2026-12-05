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
