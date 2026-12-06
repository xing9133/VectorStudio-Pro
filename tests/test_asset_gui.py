import os,tempfile,unittest
from pathlib import Path
from PIL import Image
from vectorstudio.svg_document import SVGDocument
from vectorstudio.asset_library import Library
from vectorstudio.asset_starter import seed
from vectorstudio.project_file import save_project,load_project

class DrawingTests(unittest.TestCase):
    def test_new_drawing_editable_asset_text_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"lib");self.assertEqual(seed(lib),10)
            self.assertEqual(seed(lib),0)
            doc=SVGDocument.blank(400,300);key=doc.add_asset(lib.get(lib.search("mitochondria")[0]["id"]),(40,30,160,110))
            text=doc.add_text("NF-κB",180,130,size=20)
            line=doc.add_connector((160,70),(220,70))
            self.assertEqual(doc.nodes[text].text,"NF-κB")
            self.assertIsNotNone(doc.visible_box(key))
            doc.move_many([key],20,20);doc.undo()
            original=Image.new("RGBA",(400,300),"white")
            project=p/"drawing.vsproj";save_project(project,original,doc)
            _,reopened=load_project(project)
            self.assertEqual(doc.preview().tobytes(),reopened.preview().tobytes())
            self.assertIn(line,reopened.nodes)
            self.assertEqual(reopened.nodes[text].text,"NF-κB")

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","Tk display")
class AssetGuiTests(unittest.TestCase):
    def test_actual_asset_widget_insert(self):
        import tkinter as tk
        from unittest.mock import patch
        from vectorstudio.editor_dialog import EditorDialog
        from types import SimpleNamespace
        import time
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(Path(tmp)/"assets");seed(lib)
            root=tk.Tk();doc=SVGDocument.blank(400,300)
            editor=EditorDialog(root,Image.new("RGBA",(400,300),"white"),None,"test",document=doc,blank=True,asset_library=lib)
            try:
                root.update();p=editor.asset_panel
                deadline=time.monotonic()+5
                while p.future is not None and time.monotonic()<deadline:root.update();time.sleep(.03)
                self.assertIsNone(p.future)
                key=lib.search("mitochondria")[0]["id"]
                p.tree.selection_set(key);p.insert_center();root.update()
                self.assertEqual(len([n for n in doc.root if n.get("data-vs-asset")]),1)
                canvas=editor.views[1];ox,oy,sx,sy=editor.mapping
                p.drag_key=key
                p.release(SimpleNamespace(x_root=canvas.winfo_rootx()+ox+80*sx,y_root=canvas.winfo_rooty()+oy+80*sy))
                self.assertEqual(len([n for n in doc.root if n.get("data-vs-asset")]),2)
                editor.undo();self.assertEqual(len([n for n in doc.root if n.get("data-vs-asset")]),1)
            finally:
                with patch("vectorstudio.editor_dialog.messagebox.askyesno",return_value=True):editor.close()
                root.destroy()
