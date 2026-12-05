import os
import unittest
from unittest.mock import patch
from PIL import Image

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class RegionProposalGuiTests(unittest.TestCase):
    def test_no_request_without_permission_and_review_does_not_edit(self):
        import tkinter as tk
        from tkinter import ttk
        from vectorstudio.editor_dialog import EditorDialog
        from vectorstudio.svg_document import xml
        from vectorstudio.ai_profiles import Profile
        root=tk.Tk()
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80"><rect id="a" x="20" y="20" width="30" height="30" fill="#ff0000"/></svg>'
        d=EditorDialog(root,Image.new("RGBA",(100,80),"white"),lambda p:p.write_text(svg),"fixture")
        try:
            root.update()
            before=xml(d.doc.root)
            with patch("vectorstudio.ai_profiles.load_profiles",return_value={"vision":Profile()}),patch("vectorstudio.editor_dialog.simpledialog.askstring",side_effect=["http://localhost:1234/v1","fixture"]),patch("vectorstudio.editor_dialog.messagebox.askyesno",return_value=False),patch("vectorstudio.ai_regions.suggest") as suggest:
                d.request_proposals();suggest.assert_not_called()
            d.show_proposals([{"kind":"organelle","name":"review candidate","pixel_box":[10,10,60,60]}])
            root.update()
            popup=next(w for w in d.window.winfo_children() if isinstance(w,tk.Toplevel))
            btn=next(w for w in popup.winfo_children() if isinstance(w,ttk.Button))
            btn.invoke();root.update()
            self.assertEqual(d.region,(10,10,60,60))
            d.select_region_candidates()
            self.assertEqual(d.tree.selection(),("a",))
            self.assertEqual(xml(d.doc.root),before)
            self.assertFalse(d.doc.object_sets())
        finally:
            d.close();root.destroy()
