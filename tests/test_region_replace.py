import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.region_first import trace_region
from vectorstudio.region_replace import propose,apply

class RegionReplaceTests(unittest.TestCase):
    def test_shared_path_preservation_and_atomic_undo(self):
        source='<svg xmlns="http://www.w3.org/2000/svg" width="150" height="100" viewBox="0 0 150 100"><rect id="bg" width="150" height="100" fill="#ffffff"/><path id="old" d="M20 20H55V55H20Z M110 20H140V30H110Z" fill="#884422"/><text id="protected" x="95" y="85" font-size="12">ATP</text></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p);state=xml(d.root)
            original=d.preview();box=(15,15,65,65);mask=np.zeros((50,50),bool);mask[5:40,5:40]=True
            def fake(src,dest,**kwargs):
                dest.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50" viewBox="0 0 50 50"><rect id="new" width="50" height="50" fill="#4499aa" data-structure-kind="rect"/></svg>')
            with patch("vectorstudio.region_first.trace_cell",side_effect=fake):
                result=trace_region(original,box,runtime=None,mask=mask)
            q=propose(d,original,["old"],result)
            self.assertEqual(xml(d.root),state)
            self.assertEqual(q["outside_changed_pixels"],0)
            self.assertEqual(q["cleared"].getpixel((30,30))[:3],(255,255,255))
            self.assertEqual(q["after"].getpixel((30,30))[:3],(68,153,170))
            self.assertEqual(q["after"].getpixel((120,25)),original.getpixel((120,25)))
            with self.assertRaises(ValueError):apply(d,q)
            key=apply(d,q,confirmed=True);self.assertIn(key,d.nodes)
            self.assertEqual(xml(d.nodes["protected"]),xml(SVGDocument(p).nodes["protected"]))
            d.move_many([key],30,0)
            self.assertEqual(d.preview().getpixel((30,30))[:3],(255,255,255))
            self.assertEqual(d.preview().getpixel((120,25)),original.getpixel((120,25)))
            self.assertTrue(d.undo());self.assertTrue(d.undo());self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):propose(d,Image.new("RGBA",original.size,"black"),["old"],result)
            with self.assertRaises(ValueError):propose(d,original,["protected"],result)
