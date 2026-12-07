import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw
from vectorstudio.region_first import prepare_crop,trace_region,save_result
from vectorstudio.svg_document import SVGDocument,xml

class RegionFirstTests(unittest.TestCase):
    def test_native_clip_and_group_edit(self):
        im=Image.new("RGBA",(100,90),"#ffffff");ImageDraw.Draw(im).ellipse((20,20,70,65),fill="#4488aa")
        box=(10,10,80,80);points=[(20,20),(70,20),(45,65)]
        def fake(src,dest,**kw):
            w,h=Image.open(src).size
            dest.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect id="bg" width="{w}" height="{h}" fill="#4488aa"/><circle id="detail" cx="35" cy="35" r="8" fill="#114466"/></svg>')
        with patch("vectorstudio.region_first.trace_cell",side_effect=fake):
            result=trace_region(im,box,runtime=None,points=points)
        rgb,target,mask,partial=prepare_crop(im,box,points=points)
        self.assertTrue(result["report"]["native_clip_used"])
        self.assertFalse((np.asarray(result["preview"])[:,:,3][~mask]>0).any())
        self.assertEqual(result["report"]["raster_nodes"],0)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"object.svg"
            with self.assertRaises(ValueError):save_result(result,p)
            save_result(result,p,confirmed=True);d=SVGDocument(p);state=xml(d.root)
            k=result["report"]["group_id"]
            d.move_many([k],3,0);self.assertNotEqual(xml(d.root),state)
            self.assertTrue(d.undo());self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):save_result(result,p,confirmed=True)
    def test_explicit_mask_and_bad_box(self):
        im=Image.new("RGBA",(100,100),"#abcdef")
        m=np.zeros((30,30),bool);m[4:24,4:24]=True;m[12:16,12:16]=False
        rgb,target,mask,_=prepare_crop(im,(10,10,40,40),mask=m)
        self.assertTrue(np.array_equal(np.asarray(target)[:,:,3]>0,m))
        self.assertEqual(rgb.getpixel((0,0)),(171,205,239))
        with self.assertRaises(ValueError):prepare_crop(im,(10,10,40,40),mask=m.astype(float))
        with self.assertRaises(ValueError):prepare_crop(im,(0,0,4,4))
