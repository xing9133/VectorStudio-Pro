import os
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image,ImageDraw

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires Tk display")
class QualityGuiTests(unittest.TestCase):
    def test_heatmap_and_report_save_with_real_widgets(self):
        import tkinter as tk
        from vectorstudio.quality_dialog import QualityDialog
        root=tk.Tk()
        original=Image.new("RGBA",(120,90),"white");candidate=original.copy()
        ImageDraw.Draw(candidate).rectangle((20,20,40,40),fill="black")
        dialog=QualityDialog(root,original,candidate)
        try:
            root.update()
            self.assertGreater(dialog.report["current_render"]["rgb_mae"],0)
            self.assertIsNotNone(dialog.photo)
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)
                with patch("vectorstudio.quality_dialog.filedialog.asksaveasfilename",return_value=str(p/"test.json")):
                    dialog.save_report()
                    data=json.loads((p/"test.json").read_text(encoding="utf-8"))
                    self.assertFalse(data["semantic_accuracy_verified"])
                    dialog.save_report()
                    self.assertIn("未保存",dialog.status.get())
                with patch("vectorstudio.quality_dialog.filedialog.asksaveasfilename",return_value=str(p/"test.png")):
                    dialog.save_heat()
                with Image.open(p/"test.png") as im:
                    self.assertEqual(im.getpixel((30,30)),(255,0,0))
        finally:
            dialog.close();root.destroy()
