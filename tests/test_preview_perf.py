import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from vectorstudio.svg_document import SVGDocument,render,xml
from vectorstudio.preview_surface import Surface

class PreviewPerfTests(unittest.TestCase):
    def test_exact_cache_and_mutation_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240" viewBox="0 0 320 240"><rect id="a" x="10" y="20" width="80" height="50" fill="#4488aa"/></svg>')
            with patch("vectorstudio.svg_document.render",wraps=render) as spy:
                d=SVGDocument(p);self.assertEqual(spy.call_count,1)
                first=d.preview();expected=first.tobytes()
                for _ in range(12):self.assertEqual(d.preview().tobytes(),expected)
                self.assertEqual(spy.call_count,1)
                first.putpixel((20,30),(0,0,0,0));self.assertEqual(d.preview().tobytes(),expected)
                before=xml(d.root);d.move_many(["a"],4,0)
                self.assertEqual(spy.call_count,2);actual=d.preview()
                self.assertEqual(spy.call_count,2);self.assertEqual(actual.tobytes(),render(d.root).tobytes())
                self.assertTrue(d.undo());self.assertEqual(xml(d.root),before);self.assertEqual(d.preview().tobytes(),expected)
                self.assertTrue(d.redo());self.assertEqual(d.preview().tobytes(),actual.tobytes())
                self.assertEqual(spy.call_count,2)
                # Direct XML mutation also invalidates the exact-byte key.
                d.nodes["a"].set("fill","#ff0000");self.assertEqual(d.preview().tobytes(),render(d.root).tobytes())
                self.assertNotEqual(d.preview().tobytes(),actual.tobytes())
    def test_display_reuses_same_frame_and_updates_overlay(self):
        a=Image.new("RGBA",(90,70),"#4488aa");b=Image.new("RGBA",a.size,"white")
        s=Surface()
        with patch("vectorstudio.preview_surface.ImageTk.PhotoImage",side_effect=lambda im,**kw:im.copy()) as spy:
            first=s.get(a,(45,35),None)
            for _ in range(20):self.assertIs(s.get(a,(45,35),None),first)
            self.assertEqual(spy.call_count,1)
            overlay=s.get(a,(45,35),None,overlay=b);self.assertNotEqual(overlay.tobytes(),first.tobytes())
            self.assertEqual(spy.call_count,2)
            self.assertIs(s.get(a,(45,35),None,overlay=b),overlay)
            self.assertEqual(s.get(a,(60,40),None,overlay=b).size,(60,40))
            self.assertEqual(spy.call_count,3)
            s.clear();s.get(a,(45,35),None);self.assertEqual(spy.call_count,4)
    def test_idle_redraw_coalesces_requests_and_destroy(self):
        from vectorstudio.preview_surface import IdleRedraw
        from types import SimpleNamespace
        class Widget:
            def bind(self,*args,**kwargs):pass
            def after_idle(self,fn):self.fn=fn;return "after1"
            def after_cancel(self,key):self.cancelled=key
            def winfo_exists(self):return True
        w=Widget();calls=[];r=IdleRedraw(w,lambda:calls.append(1))
        for _ in range(20):r.request()
        self.assertEqual(r.pending,"after1");w.fn();self.assertEqual(calls,[1])
        r.request();r.destroy(SimpleNamespace(widget=w));self.assertIsNone(r.pending);self.assertEqual(w.cancelled,"after1")

    def test_large_frame_and_bounded_two_frame_cache(self):
        from vectorstudio.svg_document import RENDER_CACHE_BUDGET
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"large.svg";p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="3300" height="2808" viewBox="0 0 3300 2808"><rect id="a" x="10" y="20" width="300" height="150" fill="#4488aa"/></svg>')
            with patch("vectorstudio.svg_document.render",wraps=render) as spy:
                d=SVGDocument(p);first=d.preview();self.assertEqual(spy.call_count,1)
                d.move_many(["a"],10,0);second=d.preview()
                self.assertEqual(spy.call_count,2)
                self.assertTrue(d.undo());self.assertEqual(d.preview().tobytes(),first.tobytes())
                self.assertTrue(d.redo());self.assertEqual(d.preview().tobytes(),second.tobytes())
                self.assertEqual(spy.call_count,2)
                self.assertLessEqual(d.render_cache_bytes(),RENDER_CACHE_BUDGET)
                d.clear_render_cache();self.assertEqual(d.render_cache_bytes(),0);d.preview()
                self.assertEqual(spy.call_count,3)
