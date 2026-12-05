import tempfile
from pathlib import Path
import unittest
import numpy as np
from PIL import Image
from vectorstudio.flat_repair import repair

class FlatRepairTests(unittest.TestCase):
    def test_flat_component_and_outside_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            a=np.full((50,80,4),255,np.uint8);a[:,:,:3]=(210,230,240)
            a[12:18,12:18,:3]=0
            a[12:18,50:56,:3]=0
            a[:,30:,:3]=(150,175,200)
            a[12:18,50:56,:3]=0
            # A second label is on the boundary of two colored regions.
            a[:,53:,:3]=(100,120,130)
            a[12:18,50:56,:3]=0
            b=a.copy();b[12:18,12:18,:3]=255;b[12:18,50:56,:3]=255
            b[40,70,:3]=0
            Image.fromarray(a).save(p/"source.png");Image.fromarray(b).save(p/"clean.png")
            rows=[{"ocr_polygon":[[10,10],[20,10],[20,20],[10,20]]},
                  {"ocr_polygon":[[48,10],[58,10],[58,20],[48,20]]}]
            r=repair(p/"source.png",p/"clean.png",p/"out.png",rows)
            with Image.open(p/"out.png") as im:out=np.array(im)
            self.assertEqual(r["modified_pixels"],36)
            self.assertEqual(r["repaired_components"],1)
            self.assertEqual(r["outside_permitted_changes"],0)
            self.assertTrue(np.all(out[12:18,12:18,:3]==[210,230,240]))
            self.assertTrue(np.array_equal(out[12:18,50:56],b[12:18,50:56]))
            self.assertTrue(np.array_equal(out[40,70],b[40,70]))
