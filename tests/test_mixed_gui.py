import os,unittest
from types import SimpleNamespace
from PIL import Image
@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class MixedGuiTests(unittest.TestCase):
    def test_guided_and_live_text_dialog(self):
        import tkinter as tk
        from tkinter import ttk
        from vectorstudio.mixed_dialogs import guided_dialog,text_dialog
        from vectorstudio.mixed_reconstruction import new_document
        from vectorstudio.svg_document import tag
        root=tk.Tk();root.geometry("800x600");root.update()
        try:
            im=Image.new("RGBA",(220,160),"white");d=new_document(im.size);added=[]
            e=SimpleNamespace(window=root,original=im,doc=d,region=(10,10,200,100),tree=SimpleNamespace(selection=lambda:()),mixed_added=added.append)
            def walk(w):
                for c in w.winfo_children():
                    yield c;yield from walk(c)
            def button(w,text):
                return next(c for c in walk(w) if isinstance(c,ttk.Button) and c.cget("text")==text)
            w=guided_dialog(e);root.update()
            cv=next(c for c in walk(w) if isinstance(c,tk.Canvas))
            mode=next(c for c in walk(w) if isinstance(c,ttk.Combobox));mode.set("curve")
            for x,y in ((.15,.55),(.45,.15),(.85,.55)):
                cv.event_generate("<Button-1>",x=round(cv.winfo_width()*x),y=round(cv.winfo_height()*y));root.update()
            button(w,"预览").invoke();root.update()
            self.assertEqual(str(button(w,"确认添加")["state"]),"normal")
            button(w,"确认添加").invoke();root.update()
            self.assertIn(" Q ",d.nodes[added[-1]].get("d"))
            e.region=(20,110,180,145)
            w=text_dialog(e);root.update()
            entry=next(c for c in walk(w) if isinstance(c,ttk.Entry) and not isinstance(c,ttk.Combobox))
            entry.insert(0,"NF-κB");button(w,"预览").invoke();root.update()
            self.assertEqual(str(button(w,"添加原生文字")["state"]),"normal")
            button(w,"添加原生文字").invoke();root.update()
            self.assertEqual(tag(d.nodes[added[-1]]),"text")
            self.assertEqual(d.nodes[added[-1]].text,"NF-κB")
        finally:root.destroy()
    def test_continuous_append_resets_review(self):
        import tkinter as tk
        from vectorstudio.region_trace_dialog import RegionTraceDialog
        root=tk.Tk();root.update();rows=[]
        try:
            r=RegionTraceDialog(root,Image.new("RGBA",(160,100),"white"),None,None,on_add=lambda result:rows.append(result) or True,initial_box=(10,10,50,50))
            root.update()
            for i in range(2):
                r.box=(10+i*60,10,50+i*60,50);r.result={"test":i};r.review.set(True);r.refresh()
                r.add_button.invoke();root.update()
                self.assertIsNone(r.result);self.assertFalse(r.review.get());self.assertIsNone(r.box)
            self.assertEqual(rows,[{"test":0},{"test":1}]);self.assertTrue(r.close())
        finally:root.destroy()
