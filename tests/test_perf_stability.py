import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from vectorstudio.sam_session import SamSession
from vectorstudio.svg_document import SVGDocument
from vectorstudio.canvas_pick import hits,render

class PerfStabilityTests(unittest.TestCase):
    def test_repeat_pick_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"a.svg";p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect id="a" width="100" height="100" fill="red"/></svg>')
            d=SVGDocument(p)
            with patch("vectorstudio.canvas_pick.render",wraps=render) as spy:
                self.assertEqual(hits(d,20,20,(100,100)),["a"])
                n=spy.call_count;self.assertGreater(n,0)
                for _ in range(15):self.assertEqual(hits(d,20,20,(100,100)),["a"])
                self.assertEqual(spy.call_count,n)
                d.nodes["a"].set("opacity","0")
                self.assertEqual(hits(d,20,20,(100,100)),[])
    def test_sam_reuse_reset_and_reload(self):
        class Model:
            def __init__(self):self.resets=0
            def reset_predictor(self):self.resets+=1
        models=[]
        def load(*a):m=Model();models.append(m);return m
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.pt";p.write_bytes(b"first")
            session=SamSession(load)
            for _ in range(4):self.assertEqual(session.run(p,"tiny","cpu",lambda m:123),123)
            self.assertEqual(len(models),1);self.assertEqual(models[0].resets,4)
            p.write_bytes(b"changed checkpoint")
            session.run(p,"tiny","cpu",lambda m:0);self.assertEqual(len(models),2)
            def fail(m):raise RuntimeError("bad prediction")
            with self.assertRaises(RuntimeError):session.run(p,"tiny","cpu",fail)
            self.assertIsNone(session.predictor)
            session.run(p,"tiny","cpu",lambda m:0);self.assertEqual(len(models),3)
            session.clear();self.assertIsNone(session.predictor)
    def test_lossless_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            im=Image.effect_noise((320,240),64).convert("RGBA")
            a=Path(tmp)/"default.png";b=Path(tmp)/"fast.png"
            im.save(a);im.save(b,compress_level=1)
            with Image.open(a) as x,Image.open(b) as y:self.assertEqual(x.tobytes(),y.tobytes())

    def test_failed_job_report_not_cached(self):
        from types import SimpleNamespace
        from vectorstudio.desktop_job import TraceJob
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);j=TraceJob.__new__(TraceJob)
            j._closed=j.cancelled=False;j.result=None;j._process=SimpleNamespace(poll=lambda:0)
            j._stdout=p/"out";j._stderr=p/"err";j._output=p/"result.svg";j._output.write_text("test")
            for raw in ('{"audit":{"status":"FAIL"}}','invalid json'):
                j._stdout.write_text(raw)
                for _ in range(2):
                    with self.assertRaises(RuntimeError):j.poll()
                    self.assertIsNone(j.result)
            j._stderr.write_bytes(b"x"*9000+b"END")
            self.assertLessEqual(len(j._tail(j._stderr)),8192)
            self.assertTrue(j._tail(j._stderr).endswith("END"))
    def test_window_bounds(self):
        from vectorstudio.dpi import window_size
        self.assertEqual(window_size((1920,1080),(1420,850),(1024,640)),(1420,850))
        self.assertEqual(window_size((800,600),(1420,850),(1024,640)),(800,600))
        self.assertEqual(window_size((1280,800),(1420,850),(1024,640)),(1232,700))

    def test_oversized_edit_rejected_before_render(self):
        from unittest.mock import patch
        from vectorstudio.svg_document import SVGDocument,xml
        d=SVGDocument.blank(100,100);before=xml(d.root)
        with patch("vectorstudio.svg_document.render",side_effect=AssertionError("oversized render called")):
            with self.assertRaises(ValueError):d.change(lambda:d.root.set("width","100000"))
        self.assertEqual(xml(d.root),before);self.assertFalse(d.history)
