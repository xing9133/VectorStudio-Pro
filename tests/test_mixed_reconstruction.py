import unittest
from PIL import Image
from vectorstudio.mixed_reconstruction import new_document,add_guided,guided_path,text_candidate,add_text
from vectorstudio.svg_document import xml,tag
class MixedTests(unittest.TestCase):
    def test_guided_and_text_undo(self):
        im=Image.new("RGBA",(240,160),"white");d=new_document(im.size);state=xml(d.root)
        k=add_guided(d,[(20,20),(60,55),(120,30)],curve=True,confirmed=True,width=2,head=8)
        self.assertIn(" Q ",d.nodes[k].get("d"))
        q=text_candidate(im,(20,90,140,125),"NF-κB",family="sans-serif")
        t=add_text(d,im,q,confirmed=True);self.assertEqual(tag(d.nodes[t]),"text");self.assertEqual(d.nodes[t].text,"NF-κB")
        self.assertTrue(d.undo());self.assertTrue(d.undo());self.assertEqual(xml(d.root),state)
    def test_guided_polyline(self):
        q=guided_path([(10,10),(40,10),(40,50)],head=8)
        self.assertIn(" L 40 10 L 40 50",q["d"])
        with self.assertRaises(ValueError):guided_path([(1,1),(1,1),(20,20)])

    def test_add_two_regions_and_undo(self):
        from vectorstudio.mixed_reconstruction import add_region
        from vectorstudio.region_first import trace_region
        from unittest.mock import patch
        from PIL import ImageDraw
        im=Image.new("RGBA",(120,100),"white");p=ImageDraw.Draw(im);p.rectangle((10,10,39,39),fill="#4488aa");p.rectangle((70,50,99,79),fill="#4488aa")
        def fake(src,dest,**kwargs):
            w,h=Image.open(src).size
            dest.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect id="r" width="{w}" height="{h}" fill="#4488aa" data-structure-kind="rect"/></svg>')
        d=new_document(im.size);state=xml(d.root)
        with patch("vectorstudio.region_first.trace_cell",side_effect=fake):
            a=trace_region(im,(10,10,40,40),runtime=None);b=trace_region(im,(70,50,100,80),runtime=None)
        k=add_region(d,im,a,confirmed=True);first=xml(d.root);j=add_region(d,im,b,confirmed=True)
        self.assertNotEqual(k,j);self.assertEqual(d.preview().getpixel((20,20))[:3],(68,136,170));self.assertEqual(d.preview().getpixel((80,60))[:3],(68,136,170))
        self.assertTrue(d.undo());self.assertEqual(xml(d.root),first);self.assertTrue(d.undo());self.assertEqual(xml(d.root),state)
