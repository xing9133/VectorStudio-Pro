import unittest,tempfile
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.transform_handles import positions,resize,rotate,outline
class HandlesTests(unittest.TestCase):
    def test_all_eight_handles_keep_opposite_pivot(self):
        box=(20.,30.,100.,70.)
        for k,p in positions(box).items():
            with self.subTest(handle=k):
                v=resize(box,k,8,4)
                self.assertTrue(.01<=v["sx"]<=100 and .01<=v["sy"]<=100)
                px,py=v["pivot"]
                self.assertEqual(px,100 if "w" in k else 20 if "e" in k else 60)
                self.assertEqual(py,70 if "n" in k else 30 if "s" in k else 50)
        self.assertEqual(resize(box,"se",80,40)["sx"],2)
        self.assertEqual(resize(box,"se",80,40)["sy"],2)
        v=resize(box,"nw",-40,-5,True)
        self.assertEqual(v["sx"],v["sy"])
        self.assertEqual(outline(box,v)[2],(100,70))
        self.assertEqual(resize(box,"e",-500,0)["sx"],.01)
    def test_rotation(self):
        box=(0,0,100,100)
        self.assertAlmostEqual(rotate(box,(50,0),(100,50))["angle"],90)
        self.assertEqual(rotate(box,(50,0),(62,0),True)["angle"],15)
        with self.assertRaises(ValueError):rotate(box,(50,0),(50,50))
    def test_actual_native_transform_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"a.svg";p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200" viewBox="0 0 300 200"><rect id="r" x="20" y="30" width="80" height="40" fill="#ff0000"/></svg>')
            d=SVGDocument(p);before=xml(d.root)
            d.transform_many(["r"],**resize((20,30,100,70),"se",80,40))
            self.assertEqual(d.preview().getchannel("A").getbbox(),(20,30,180,110))
            self.assertEqual(len(d.history),1)
            d.undo();self.assertEqual(xml(d.root),before)
            d.redo();self.assertEqual(d.preview().getchannel("A").getbbox(),(20,30,180,110))
if __name__=="__main__":unittest.main()
