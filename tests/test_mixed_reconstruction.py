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
