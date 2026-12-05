import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.polygon_cut import polygon

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="150" height="100" viewBox="0 0 150 100"><path id="p" d="M 10 10 L 90 10 L 90 60 L 10 60 Z M 20 20 L 20 40 L 40 40 L 40 20 Z" fill="#226688"/><rect id="other" x="100" y="20" width="20" height="20" fill="#ff0000"/></svg>'
class CutTests(unittest.TestCase):
    def test_exact_integer_cut_hole_move_undo(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"src.svg";p.write_text(SVG);d=SVGDocument(p);before=d.preview();state=xml(d.root)
            r=d.cut_polygon(["p"],[(50,0),(95,0),(95,70),(50,70)])
            self.assertEqual(len(r["cut"]),1,r)
            self.assertTrue(r["document_pixels_exact"])
            self.assertEqual(d.preview().tobytes(),before.tobytes())
            self.assertEqual(d.preview().getpixel((30,30))[3],0)
            cut=xml(d.root);d.move_many(r["inside_ids"],0,20)
            self.assertEqual(d.preview().getpixel((65,15))[3],0)
            self.assertEqual(d.preview().getpixel((65,75))[:3],(34,102,136))
            self.assertEqual(d.preview().getpixel((105,25)),before.getpixel((105,25)))
            d.undo();self.assertEqual(xml(d.root),cut)
            d.undo();self.assertEqual(xml(d.root),state)
    def test_diagonal_seam_is_never_silently_accepted(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"src.svg";p.write_text(SVG);d=SVGDocument(p);state=xml(d.root);before=d.preview()
            r=d.cut_polygon(["p"],[(0,0),(100,0),(100,100)])
            self.assertEqual(d.preview().tobytes(),before.tobytes())
            if not r["cut"]:self.assertEqual(xml(d.root),state)
            d.lock("p")
            with self.assertRaises(ValueError):d.cut_polygon(["p"],[(50,0),(95,0),(95,70),(50,70)])
        with self.assertRaises(ValueError):polygon([(0,0),(30,30),(0,30),(30,0)],(100,100))
