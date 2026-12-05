from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.project_file import save_project,load_project
from PIL import Image

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100"><rect id="a" x="5" y="5" width="30" height="20" fill="#ff0000"/><rect id="b" x="50" y="5" width="30" height="20" fill="#ff0000"/><text id="t" x="10" y="70" font-size="12">NF-KB</text></svg>'

class ScientificEditTests(unittest.TestCase):
    def test_batch_color_atomic_and_scientific_text_roundtrip(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG,encoding="utf-8")
            d=SVGDocument(p);state=xml(d.root)
            d.style_many(["a","b"],fill="#008855")
            for x in (10,60):self.assertEqual(d.preview().getpixel((x,10))[:3],(0,136,85))
            d.undo();self.assertEqual(xml(d.root),state)
            d.redo();d.lock("b");locked=xml(d.root)
            with self.assertRaises(ValueError):d.style_many(["a","b"],fill="#111111")
            self.assertEqual(xml(d.root),locked)
            d.style("t",text="NF-κB Ca²⁺ O₂",font_family="Arial",font_size=14,font_weight="bold",font_style="italic",fill="#123456")
            out=Path(tmp)/"test.vsproj"
            save_project(out,Image.new("RGBA",(200,100),"white"),d)
            _,restored=load_project(out)
            t=restored.nodes["t"]
            self.assertEqual(t.text,"NF-κB Ca²⁺ O₂")
            self.assertEqual(t.get("font-weight"),"bold")
            self.assertEqual(t.get("fill"),"#123456")
            self.assertEqual(p.read_text(encoding="utf-8"),SVG)
