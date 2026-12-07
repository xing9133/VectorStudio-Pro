import os,unittest
from types import SimpleNamespace
import numpy as np
from PIL import Image
@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class MaskBrushGuiTests(unittest.TestCase):
    def test_add_remove_undo_confirm(self):
        import tkinter as tk
        from vectorstudio.mask_brush_dialog import MaskBrush
        root=tk.Tk();results=[]
        try:
            m=np.zeros((80,80),bool);m[20:60,20:60]=True
            b=MaskBrush(root,Image.new("RGBA",(80,80),"white"),m,results.append);root.update()
            def event(x,y):return SimpleNamespace(x=x*b.sx,y=y*b.sy)
            b.start(event(35,35));b.end(event(40,35))
            self.assertFalse(b.mask[35,35]);b.undo();self.assertTrue(np.array_equal(m,b.mask))
            b.mode.set("add");b.start(event(8,8));b.end(event(14,8))
            self.assertTrue(b.mask[8,10]);b.accept()
            self.assertEqual(len(results),1);self.assertTrue(results[0][8,10]);self.assertFalse(m[8,10])
        finally:root.destroy()
