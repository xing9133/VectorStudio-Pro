from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from PIL import Image
from vectorstudio.text_mask import protect

class ProtectedCleanupTests(unittest.TestCase):
    def test_exact_outside_rgba_and_inside_edit(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);a=np.zeros((200,200,4),np.uint8)
            a[:,:,:3]=(30,80,150);a[:,:,3]=255
            a[160:165,100:105,3]=45
            b=a.copy();b[20:30,20:30,:3]=255;b[160:165,100:105]=0
            Image.fromarray(a).save(p/"src.png");Image.fromarray(b).save(p/"clean.png")
            row={"ocr_polygon":[[18,18],[32,18],[32,32],[18,32]]}
            r=protect(p/"src.png",p/"clean.png",p/"guarded.png",[row])
            out=np.array(Image.open(p/"guarded.png"))
            self.assertEqual(r["restored_outside_pixels"],25)
            self.assertEqual(r["changed_inside_pixels"],100)
            self.assertTrue(np.array_equal(out[160:165],a[160:165]))
            self.assertTrue(np.array_equal(out[20:30,20:30],b[20:30,20:30]))
            self.assertTrue(r["outside_pixels_equal_source"])
            with self.assertRaises(ValueError):protect(p/"src.png",p/"clean.png",p/"guarded.png",[row])
            with self.assertRaises(ValueError):protect(p/"src.png",p/"clean.png",p/"bad.png",[{"ocr_polygon":[[0,0],[200,0],[200,200],[0,200]]}])
