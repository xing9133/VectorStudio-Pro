import tempfile
import unittest
from pathlib import Path
from PIL import Image
from vectorstudio import ocr
from vectorstudio.tiled_ocr import detect_tiled,starts,lift

class FixtureRuntime:
    def __init__(self):self.count=0
    def prepare(self,source,work):
        # The test is 1600x600. Second tile begins at x=576.
        x=(0,576)[self.count];self.count+=1
        def row(label,box,confidence):
            a,b,c,d=box
            return {"content":label,"ocr_polygon":[[a,b],[c,b],[c,d],[a,d]],"ocr_confidence":confidence,"x":999}
        rows=[row("NF-KB" if x==0 else "NF-κB",(650-x,100,750-x,130),.8 if x==0 else .9)]
        if x==0:rows.append(row("clipped",(1000,50,1023,70),.99))
        ocr._write_json(work/"text-manifest.json",{**ocr._identity(source),"text_elements":rows})

class TiledTests(unittest.TestCase):
    def test_merge_source_coordinates_and_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"input.png";out=p/"review.json"
            Image.new("RGB",(1600,600),"white").save(src)
            before=src.read_bytes();rt=FixtureRuntime()
            r=detect_tiled(src,out,rt)
            self.assertEqual((r["tiles"],r["duplicates"],r["rejected"]),(2,1,1))
            doc=ocr._json(out);row=doc["text_elements"][0]
            self.assertEqual(row["content"],"NF-κB")
            self.assertEqual(row["alternatives"],["NF-KB"])
            self.assertEqual(row["ocr_polygon"][0],[650,100])
            self.assertNotIn("x",row);self.assertFalse(row["approved"])
            row["approved"]=True
            a=ocr._approved(doc,ocr._identity(src))[0]
            self.assertTrue(a["refit"]);self.assertNotIn("alternatives",a)
            self.assertEqual(src.read_bytes(),before)
            with self.assertRaises(ValueError):detect_tiled(src,out,rt)
    def test_grid_covers_edges(self):
        self.assertEqual(starts(2048,1024,192),[0,832,1024])
        self.assertEqual(starts(512,1024,192),[0])
        self.assertIsNone(lift({"content":"bad","ocr_polygon":[[0,0],[1,0],[1,1],[0,1]]},(0,0,100,100),(100,100)))
