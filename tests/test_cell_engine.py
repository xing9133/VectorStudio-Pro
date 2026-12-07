"""Local adapter contract tests plus opt-in genuine pinned upstream test."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from vectorstudio.cell_engine import trace_cell, safe_svg, LocalCellRuntime
from vectorstudio.desktop_job import TraceJob


def fixture(path):
    image = Image.new("RGB", (180, 120), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((15, 15, 75, 100), fill="#3c91c2")
    draw.ellipse((100, 20, 160, 90), fill="#d18843")
    image.save(path)
    return path


class FakeRuntime:
    """Only tests output validation; not evidence of engine accuracy."""
    def render(self, source, output, backend):
        output.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 120" width="180" height="120"><rect width="20" height="20" fill="blue"/></svg>', encoding="utf-8")


class CellContract(unittest.TestCase):
    def test_publish_source_hash_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as folder:
            src = fixture(Path(folder) / "原图.png")
            out = Path(folder) / "结果.svg"
            original = src.read_bytes()
            result = trace_cell(src, out, runtime=FakeRuntime())
            self.assertEqual(result["engine"], "cell-precision")
            self.assertEqual(result["audit"]["status"], "PASS")
            self.assertEqual(src.read_bytes(), original)
            payload = out.read_bytes()
            with self.assertRaises(FileExistsError):
                trace_cell(src, out, runtime=FakeRuntime())
            self.assertEqual(out.read_bytes(), payload)

    def test_reject_active_svg_and_raster(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "bad.svg"
            for markup in ['<image href="data:image/png;base64,x"/>',
                           '<rect fill="url(https://example.invalid/a)" />',
                           '<rect onclick="bad()"/>', '<script/>']:
                out.write_text('<svg xmlns="http://www.w3.org/2000/svg">'+markup+'</svg>', encoding="utf-8")
                with self.assertRaises(ValueError):
                    safe_svg(out)

    def test_high_color_adapter_forwards_only_fixed_palette_option(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            rt=object.__new__(LocalCellRuntime)
            rt.checkout=root;rt.python=Path(sys.executable);rt.env={};rt.recovered=False
            with patch.object(rt,"run") as run:
                rt.render(root/"source.png",root/"result.svg","precision-64")
                args=run.call_args.args[0]
                self.assertEqual(args[args.index("--backend")+1],"precision")
                self.assertEqual(args[args.index("--colors")+1],"64")
                self.assertEqual(args[args.index("--ai-mode")+1],"off")
            src=fixture(root/"input.png")
            result=trace_cell(src,root/"out.svg",runtime=FakeRuntime(),engine="cell-precision-64")
            self.assertEqual(result["quality"],"precision-64")

    def test_high_resolution_shape_limit_retry_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);src=root/"large.png";out=root/"out.svg"
            Image.new("RGB",(2000,1200),"white").save(src)
            rt=object.__new__(LocalCellRuntime);rt.checkout=root;rt.python=Path(sys.executable);rt.env={};rt.recovered=False
            with patch.object(rt,"run",side_effect=[RuntimeError("ERROR: Precision shape limit reached"),""]) as run:
                rt.render(src,out,"precision-64")
                self.assertEqual(run.call_count,2)
                args=run.call_args.args[0];self.assertEqual(args[-2:],["--max-shapes","20000"])
                self.assertIn("--colors",args)
            with patch.object(rt,"run",side_effect=RuntimeError("unrelated error")) as run:
                with self.assertRaises(RuntimeError):rt.render(src,out,"precision-64")
                self.assertEqual(run.call_count,1)
            with patch.object(rt,"run",side_effect=RuntimeError("Precision shape limit reached")) as run:
                with self.assertRaises(RuntimeError):rt.render(src,out,"precision-64")
                self.assertEqual(run.call_count,2)

    def test_wrong_canvas_not_published(self):
        class Wrong(FakeRuntime):
            def render(self, source, output, backend):
                super().render(source, output, backend)
                output.write_text(output.read_text().replace("0 0 180 120", "0 0 18 12"))
        with tempfile.TemporaryDirectory() as folder:
            src = fixture(Path(folder) / "input.png")
            out = Path(folder) / "output.svg"
            with self.assertRaises(ValueError):
                trace_cell(src, out, runtime=Wrong())
            self.assertFalse(out.exists())


LIVE = os.environ.get("VECTORSTUDIO_CELL_TEST") == "1"


@unittest.skipUnless(LIVE, "requires separately provisioned pinned cell-su7free")
class CellReal(unittest.TestCase):
    def test_real_high_color_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);src=fixture(root/"input.png")
            rt=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
            result=trace_cell(src,root/"output.svg",runtime=rt,engine="cell-precision-64")
            self.assertEqual(result["audit"]["status"],"PASS")
            self.assertEqual(result["audit"]["raster_node_count"],0)

    def test_real_cli_process_and_render(self):
        with tempfile.TemporaryDirectory() as folder:
            src = fixture(Path(folder) / "input.png")
            out = Path(folder) / "output.svg"
            original = hashlib.sha256(src.read_bytes()).hexdigest()
            job = TraceJob(src, "style", engine="cell-precision",
                           cell_checkout=os.environ["VECTORSTUDIO_CELL_CHECKOUT"],
                           cell_python=os.environ["VECTORSTUDIO_CELL_PYTHON"])
            try:
                deadline = time.monotonic() + 100
                report = None
                while not (report := job.poll()) and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertIsNotNone(report)
                self.assertEqual(report["engine"], "cell-precision")
                self.assertEqual(job.preview().size, (180, 120))
                job.export(out)
                self.assertEqual(report["audit"]["raster_node_count"], 0)
                self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), original)
            finally:
                job.close()

    @unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST") == "1", "requires Tk display")
    def test_real_desktop_engine_switch(self):
        import tkinter as tk
        from vectorstudio.desktop import Desktop
        with tempfile.TemporaryDirectory() as folder:
            src = fixture(Path(folder) / "input.png")
            root = tk.Tk()
            app = Desktop(root)
            try:
                app.set_source(src)
                app.confirm.invoke()
                app.engine_choice.set("cell-precision")
                app.engine_changed()
                app.start_button.invoke()
                end = time.monotonic() + 100
                while app.timer is not None and time.monotonic() < end:
                    root.update()
                    time.sleep(.03)
                self.assertIsNone(app.timer)
                self.assertIsNotNone(app.job.result)
                self.assertEqual(app.job.result["engine"], "cell-precision")
                self.assertIsNotNone(app.images[1])
            finally:
                app.close()
