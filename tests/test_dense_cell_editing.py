"""Dense trace regression: real native rendering and Tk selection events."""
import os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml,render,tag
from vectorstudio.canvas_pick import hits
from vectorstudio import canvas_pick

def dense_svg():
    # 2300 independent polygon fragments; synthetic, no private images.
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="1536" height="1087" viewBox="0 0 1536 1087">',
           '<rect id="bg" width="1536" height="1087" fill="#ffffff"/>']
    for i in range(2300):
        x=20+(i%76)*19;y=10+(i//76)*11
        parts.append(f'<path id="p{i}" d="M {x} {y} L {x+8} {y} L {x+8} {y+5} L {x} {y+5} Z" fill="#778899" stroke="none"/>')
    parts.append('<g id="g" transform="translate(800 500)"><rect id="target" width="80" height="70" fill="#aa3344"/></g>')
    parts.append('<g id="vs-graphics-layer" data-name="Graphics"><rect id="primitive" x="900" y="610" width="60" height="40" fill="#33aa77"/></g>')
    parts.append('</svg>')
    return ''.join(parts)

class DensePickingTests(unittest.TestCase):
    def test_dense_hit_move_color_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"dense.svg";p.write_text(dense_svg());d=SVGDocument(p)
            size=d.preview().size;before=xml(d.root);im=d.preview()
            self.assertEqual(hits(d,822,520,size,limit=1),["g"])
            self.assertEqual(hits(d,822,520,size,deep=True,limit=1),["target"])
            self.assertEqual(hits(d,923,630,size,limit=1),["primitive"])
            self.assertEqual(hits(d,23,12,size,limit=1),["p0"])
            self.assertEqual(xml(d.root),before)
            d.style("target",fill="#0066ff")
            self.assertNotEqual(d.preview().getpixel((822,520)),im.getpixel((822,520)))
            self.assertTrue(d.undo());self.assertEqual(xml(d.root),before)
            d.move_many(["p0"],dx=0,dy=700)
            self.assertEqual(hits(d,23,712,size,limit=1),["p0"])
            self.assertTrue(d.undo());self.assertEqual(xml(d.root),before)
    def test_leaf_clip_and_locked_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"clip.svg";p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200"><defs><clipPath id="c"><rect x="20" y="20" width="20" height="20"/></clipPath></defs><g id="g" clip-path="url(#c)"><rect id="child" width="200" height="200" fill="red"/></g></svg>')
            d=SVGDocument(p);size=d.preview().size
            self.assertEqual(hits(d,25,25,size,deep=True,limit=1),["child"])
            self.assertEqual(hits(d,100,100,size,deep=True,limit=1),[])
            d.lock("g");self.assertEqual(hits(d,25,25,size,deep=True,limit=1),[])

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class DenseGUI(unittest.TestCase):
    def test_actual_canvas_press_and_ocr_jpeg(self):
        import tkinter as tk
        from vectorstudio.editor_dialog import EditorDialog
        from vectorstudio.ocr_dialog import OCRDialog
        root=tk.Tk()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/"dense.svg";p.write_text(dense_svg());d=SVGDocument(p)
                original=d.preview();e=EditorDialog(root,original,None,"Dense synthetic",document=d)
                root.update()
                e.deep_pick.set(True)
                x,y=e.screen_point((822,520))
                e.views[1].event_generate("<ButtonPress-1>",x=round(x),y=round(y))
                e.views[1].event_generate("<ButtonRelease-1>",x=round(x),y=round(y))
                root.update()
                self.assertEqual(e.tree.selection(),("target",))
                self.assertEqual(e.selected,"target")
                e.execute(lambda:e.doc.style("target",fill="#0066ff"))
                self.assertNotEqual(e.preview.getpixel((822,520)),original.getpixel((822,520)))
                e.undo();self.assertEqual(e.preview.tobytes(),original.tobytes())
                self.assertIn("0/0 条可见可编辑原生文字",e.object_summary.get())
                e.window.destroy();root.update()
                jpg=Path(tmp)/"reference.jpg";original.convert("RGB").save(jpg)
                raw=jpg.read_bytes()
                o=OCRDialog(root,jpg,original,"style")
                self.assertNotEqual(o.source,jpg)
                self.assertEqual(o.source.suffix,".png")
                self.assertTrue(o.source.is_file());self.assertEqual(Image.open(o.source).size,original.size)
                self.assertEqual(jpg.read_bytes(),raw)
                work=o.source;self.assertTrue(o.close());self.assertFalse(work.exists())
        finally:root.destroy()

if __name__=="__main__":unittest.main()
