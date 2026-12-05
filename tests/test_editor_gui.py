import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from PIL import Image

from vectorstudio.svg_document import SVGDocument,NS,white,matrix

FIXTURE='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><defs><linearGradient id="grad"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#00ff00"/></linearGradient></defs><g id="group" transform="translate(20 10) scale(2)"><rect id="cell" x="5" y="5" width="20" height="15" fill="url(#grad)"/></g><text id="label" x="100" y="80" font-size="18">NF-κB</text></svg>'

class DocumentTests(unittest.TestCase):
    def test_edit_actual_svg_and_preserve_defs(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"source.svg";p.write_text(FIXTURE,encoding="utf-8")
            d=SVGDocument(p)
            before=d.visible_box("cell")
            self.assertIsNotNone(before)
            d.transform("cell",dx=20,dy=10)
            after=d.visible_box("cell")
            for a,b,v in zip(after,before,(20,10,20,10)):self.assertAlmostEqual(a-b,v,delta=1)
            d.style("cell",fill="#224488")
            self.assertEqual(white(d.preview()).getpixel((60,40)),(34,68,136))
            d.style("label",text="ATP8A1",font_size=15)
            d.undo();self.assertEqual(d.nodes["label"].text,"NF-κB")
            d.redo();self.assertEqual(d.nodes["label"].text,"ATP8A1")
            d.visibility("cell",True);self.assertIsNone(d.visible_box("cell"))
            d.undo();self.assertIsNotNone(d.visible_box("cell"))
            q=Path(folder)/"edit.svg";d.export(q)
            root=ET.parse(q).getroot()
            self.assertIsNotNone(root.find(".//{"+NS+"}linearGradient"))
            self.assertEqual(root.find(".//{"+NS+"}text").text,"ATP8A1")
            self.assertEqual(p.read_text(encoding="utf-8"),FIXTURE)
            with self.assertRaises(ValueError):d.export(q)
            with self.assertRaises(ValueError):d.style("cell",fill="url(https://example.invalid/x)")

    def test_matrix_order(self):
        self.assertEqual(matrix("translate(20 10) scale(2)"),(2,0,0,2,20,10))

    def test_rotate_and_scale_native_object(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"source.svg";p.write_text(FIXTURE,encoding="utf-8")
            d=SVGDocument(p);a,b,c,e=d.visible_box("cell")
            d.transform("cell",sx=1.5,sy=1,angle=90,pivot=((a+c)/2,(b+e)/2))
            x,y,X,Y=d.visible_box("cell")
            self.assertAlmostEqual(X-x,e-b,delta=2)
            self.assertAlmostEqual(Y-y,(c-a)*1.5,delta=2)

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires Tk display")
class EditorGuiTests(unittest.TestCase):
    def test_editor_real_widgets_and_svg_save(self):
        import tkinter as tk
        from vectorstudio.editor_dialog import EditorDialog
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"edited.svg"
            root=tk.Tk()
            editor=EditorDialog(root,Image.new("RGBA",(200,120),"white"),
                                lambda path:path.write_text(FIXTURE,encoding="utf-8"),"fixture")
            try:
                root.update()
                editor.tree.selection_set("cell");root.update()
                self.assertEqual(editor.selected,"cell")
                self.assertIsNotNone(editor.box)
                editor.execute(lambda:editor.doc.transform("cell",dx=20))
                editor.undo();editor.redo()
                with patch("vectorstudio.editor_dialog.filedialog.asksaveasfilename",return_value=str(p)):
                    editor.save()
                self.assertTrue(p.is_file())
                self.assertEqual(SVGDocument(p).nodes["cell"].get("transform"),"matrix(1 0 0 1 10 0)")
            finally:
                with patch("vectorstudio.editor_dialog.messagebox.askyesno",return_value=True):editor.close()
                root.destroy()
