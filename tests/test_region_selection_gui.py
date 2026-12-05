import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires Tk display")
class RegionSelectionGuiTests(unittest.TestCase):
    def test_draw_source_region_and_open_repair_dialog(self):
        import tkinter as tk
        from vectorstudio.editor_dialog import EditorDialog
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><rect id="a" x="20" y="20" width="30" height="30" fill="red"/></svg>'
        root=tk.Tk()
        editor=EditorDialog(root,Image.new("RGBA",(200,120),"white"),
                            lambda path:path.write_text(svg,encoding="utf-8"),"fixture")
        try:
            root.update()
            x,y,sx,sy=editor.source_mapping
            def event(a,b):return SimpleNamespace(x=round(x+a*sx),y=round(y+b*sy))
            editor.region_press(event(10,10))
            editor.region_motion(event(60,65))
            editor.region_release(event(60,65))
            self.assertIsNotNone(editor.region)
            for actual,want in zip(editor.region,(10,10,60,65)):
                self.assertAlmostEqual(actual,want,delta=1)
            editor.tree.selection_set("a");root.update()
            with patch("vectorstudio.editor_dialog.simpledialog.askstring",return_value=None) as ask:
                editor.rebuild_region()
                self.assertEqual(ask.call_args.kwargs["initialvalue"],",".join(map(str,editor.region)))
            editor.clear_region()
            self.assertIsNone(editor.region)
        finally:
            editor.close();root.destroy()
