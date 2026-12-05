import os
import unittest
from types import SimpleNamespace
from PIL import Image
@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires Tk display")
class MaskPickerGuiTests(unittest.TestCase):
    def test_click_polygon_and_explicit_review(self):
        import tkinter as tk
        from tkinter import ttk
        from vectorstudio.mask_picker import PolygonPicker,review
        root=tk.Tk();points=[];keys=[]
        try:
            picker=PolygonPicker(root,Image.new("RGBA",(100,80),"white"),(10,10,70,70),points.append)
            for x,y in [(10,10),(40,10),(30,40)]:picker.add(SimpleNamespace(x=x*picker.sx,y=y*picker.sy))
            picker.accept()
            self.assertEqual(points[0],[(20.,20.),(50.,20.),(40.,50.)])
            review(root,{"rows":[{"id":"a","kind":"rect","fill":"#ff0000","whole":True,"near":False,"coverage":1.0},
                 {"id":"b","kind":"path","fill":"#000000","whole":False,"near":True,"coverage":.9}],
                 "whole":["a"],"near":["b"]},keys.append)
            root.update()
            dlg=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
            next(w for w in dlg.winfo_children() if isinstance(w,ttk.Button)).invoke()
            self.assertEqual(keys,[["a"]])
        finally:root.destroy()
