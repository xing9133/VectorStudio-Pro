import tempfile,unittest
from pathlib import Path
from zipfile import ZipFile
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Inches
from vectorstudio.asset_library import Library
from vectorstudio.asset_servier import import_kits,download

class ServierTests(unittest.TestCase):
    def test_local_deck_import_and_credit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);prs=Presentation()
            slide=prs.slides.add_slide(prs.slide_layouts[6])
            s=slide.shapes.add_shape(MSO_SHAPE.OVAL,Inches(1),Inches(1),Inches(2),Inches(1))
            s.fill.solid();s.fill.fore_color.rgb=RGBColor(100,150,200);s.line.fill.background()
            s._element.remove(s._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}style"))
            deck=p/"cells.pptx";prs.save(deck)
            z=p/"kits.zip"
            with ZipFile(z,"w") as f:f.write(deck,"kits/cells.pptx")
            lib=Library(p/"library")
            result=import_kits(z,lib)
            self.assertEqual(result["added"],1)
            key=lib.search()[0]["id"]
            self.assertIn("Servier Medical Art",lib.sources(key)[0]["provenance"])
            self.assertTrue(lib.sources(key)[0]["license"].startswith("Review required:"))
            self.assertEqual(import_kits(z,lib)["duplicates"],1)
            with self.assertRaises(ValueError):download(lib)
if __name__=="__main__":unittest.main()
