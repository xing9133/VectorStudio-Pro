import unittest
import numpy as np
from PIL import Image
from vectorstudio.region_mask import predict_box,paint
class Fake:
    def set_image(self,a):self.shape=a.shape
    def predict(self,**kw):
        self.kw=kw;x,y,X,Y=map(int,kw["box"]);h,w=self.shape[:2]
        a=np.zeros((3,h,w),np.float32)
        a[0,y:Y+1,x:X+1]=1;a[1,y+2:Y-1,x+2:X-1]=1;a[2]=a[1]
        a[0,max(0,y-1),x]=1
        return a,np.array([.7,.9,.8]),None
class RegionMaskTests(unittest.TestCase):
    def test_registered_candidates(self):
        p=Fake();rows=predict_box(Image.new("RGBA",(100,100),"white"),(20,20,60,60),p)
        self.assertEqual(len(rows),2);self.assertEqual(rows[0]["mask"].shape,(40,40))
        self.assertEqual(rows[0]["model_index"],1);self.assertEqual(rows[1]["clipped_pixels"],1)
        self.assertFalse(p.kw["return_logits"])
    def test_foreground_background(self):
        m=np.zeros((50,50),bool)
        a=paint(m,[(5,5),(30,5)],3,True);self.assertTrue(a[5,20]);self.assertFalse(m.any())
        b=paint(a,[(20,5)],5,False);self.assertFalse(b[5,20]);self.assertTrue(b[5,5])
        self.assertFalse(b[40,40])
        with self.assertRaises(ValueError):paint(m,[(60,5)],3,True)
