from pathlib import Path
import tempfile
import unittest
import os
from PIL import Image,ImageDraw
from vectorstudio.fusion import metrics,heatmap,choose,reconstruct
from vectorstudio.desktop_job import TraceJob
from vectorstudio.cell_engine import LocalCellRuntime

def fixture(path):
    im=Image.new("RGBA",(240,160),"white")
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((20,20,110,130),radius=15,fill="#397ca5")
    d.ellipse((145,45,215,115),fill="#dd8c42")
    d.line((115,80,140,80),fill="#333333",width=4)
    im.save(path)
    return path

class FusionTests(unittest.TestCase):
    def test_identical_and_displaced_metrics(self):
        a=Image.new("RGBA",(120,90),"white")
        ImageDraw.Draw(a).rectangle((15,20,50,60),fill="red")
        b=a.copy();ImageDraw.Draw(b).rectangle((15,20,50,60),fill="blue")
        self.assertEqual(metrics(a,a)["ssim"],1)
        self.assertEqual(metrics(a,a)["visual_loss"],0)
        self.assertGreater(metrics(a,b)["visual_loss"],0)
        self.assertEqual(heatmap(a,b).getpixel((0,0)),(255,255,255))
        self.assertLess(heatmap(a,b).getpixel((30,30))[1],50)
        with self.assertRaises(ValueError):metrics(a,Image.new("RGB",(20,20)))

    def test_complexity_only_near_tie(self):
        def row(name,loss,paths):
            return dict(status="ok",candidate=name,visual_loss=loss,path_commands=paths,vector_elements=paths,svg_bytes=100)
        self.assertEqual(choose([row("best",.01,100),row("near",.0105,20),row("bad",.02,1)])["candidate"],"near")
        with self.assertRaises(RuntimeError):choose([dict(status="rejected")])

    def test_real_free_svg_candidates_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=fixture(p/"src.png");out=p/"out.svg";before=src.read_bytes()
            r=reconstruct(src,out)
            self.assertEqual(len(r["fusion"]["candidates"]),2)
            self.assertTrue(all(c["status"]=="ok" for c in r["fusion"]["candidates"]))
            self.assertEqual(r["audit"]["raster_node_count"],0)
            self.assertEqual(src.read_bytes(),before)
            self.assertFalse(r["fusion"]["semantic_accuracy_verified"])
            with self.assertRaises(FileExistsError):reconstruct(src,out)

    @unittest.skipUnless(os.environ.get("VECTORSTUDIO_CELL_TEST")=="1","requires pinned cell runtime")
    def test_actual_dual_engine_candidate_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=fixture(p/"src.png");out=p/"out.svg"
            rt=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
            r=reconstruct(src,out,cell_runtime=rt)
            self.assertEqual(len(r["fusion"]["candidates"]),4)
            self.assertTrue(any(c["engine"]=="cell-precision" and c["status"]=="ok" for c in r["fusion"]["candidates"]))
            self.assertTrue(r["fusion"]["external_cell_runtime_used"])
            self.assertTrue(out.is_file())
