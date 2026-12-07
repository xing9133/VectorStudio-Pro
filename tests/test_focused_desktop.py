"""Real Tk smoke for the focused desktop, without model or network requests."""
import tkinter as tk
import os
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from vectorstudio.desktop import Desktop
from vectorstudio.ai_draw_dialog import AIDrawDialog

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200" viewBox="0 0 300 200"><circle id="shape" cx="100" cy="100" r="30" fill="#88aacc"/></svg>'

def buttons(widget):
    out=[]
    for w in widget.winfo_children():
        if w.winfo_class()=="TButton" and w.winfo_ismapped():out.append(str(w.cget("text")))
        out.extend(buttons(w))
    return out

class FocusedDesktopTests(unittest.TestCase):
    def setUp(self):
        try:self.root=tk.Tk()
        except tk.TclError:
            if os.environ.get('VECTORSTUDIO_REQUIRE_GUI')=='1':raise
            self.skipTest('Tk display unavailable; run dedicated GUI acceptance')
    def tearDown(self):
        try:self.root.destroy()
        except tk.TclError:pass
    def test_default_semantic_and_experimental_toggle(self):
        d=AIDrawDialog(self.root,lambda doc:None)
        self.root.update()
        self.assertFalse(d.experiments_visible)
        self.assertTrue(d.core_panel.winfo_ismapped())
        self.assertFalse(d.experiment_panel.winfo_ismapped())
        self.assertIn("AI 通用对象识别",buttons(d.window))
        self.assertNotIn("SVG 局部精修",buttons(d.window))
        self.assertNotIn("高级实验功能…",buttons(d.window))
        self.assertNotIn("TT 2.6 SVG 缓存",buttons(d.window))
        self.assertNotIn("直接生成 SVG",buttons(d.window))
        with patch("vectorstudio.ai_draw_dialog.messagebox.askyesno",return_value=False):d.toggle_experiments()
        self.assertFalse(d.experiments_visible)
        with patch("vectorstudio.ai_draw_dialog.messagebox.askyesno",return_value=True):d.toggle_experiments()
        self.root.update()
        self.assertTrue(d.experiment_panel.winfo_ismapped())
        self.assertFalse(d.core_panel.winfo_ismapped())
        self.assertIn("直接生成 SVG",buttons(d.window))
        d.set_experimental(False);self.root.update()
        self.assertIn("审阅后生成对象组",buttons(d.window))
        self.assertTrue(d.close())
    def test_main_existing_svg_routes(self):
        d=Desktop(self.root);self.root.update()
        self.assertNotIn("AI 语义重建…",buttons(self.root))
        self.assertIn("独立对象识别…",buttons(self.root))
        self.assertNotIn("批量转换（Free-Svg）",buttons(self.root))
        self.assertNotIn("全图 OCR（可选）…",buttons(self.root))
        self.assertNotIn("框选 OCR（可选）",buttons(self.root))
        self.assertEqual(tuple(d.engine_picker["values"]),("cell-precision-64","free-svg"))
        self.assertIn("打开已有 SVG…",buttons(self.root))
        self.assertNotIn("新建绘图…",buttons(self.root))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.svg";path.write_bytes(SVG)
            with patch("vectorstudio.desktop.filedialog.askopenfilename",return_value=str(path)),patch("vectorstudio.desktop.messagebox.askyesno",return_value=False),patch("vectorstudio.editor_dialog.EditorDialog") as editor:
                d.open_existing_svg()
                kwargs=editor.call_args.kwargs
                self.assertTrue(kwargs["blank"])
                self.assertIn("shape",kwargs["document"].nodes)
            with patch("vectorstudio.desktop.filedialog.askopenfilename",return_value=str(path)),patch("vectorstudio.pptx_dialog.PPTXDialog") as export:
                d.export_existing_svg()
                snapshot=Path(tmp)/"snapshot.svg";export.call_args.args[1](snapshot)
                self.assertTrue(snapshot.is_file())
            self.assertEqual(path.read_bytes(),SVG)
        d.editor_dialog=None;d.pptx_dialog=None
        d.close()
if __name__=="__main__":unittest.main()
