import hashlib
import os
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from vectorstudio.engine import trace_diagram


class TraceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "项目.png"
        self.dst = self.root / "项目.svg"
        im = Image.new("RGB", (176, 108), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((15, 15, 64, 89), fill="#2277a2")
        draw.ellipse((96, 15, 153, 89), fill="#d78b39")
        im.save(self.src)

    def test_png_to_editable_svg_and_source_unchanged(self):
        digest = hashlib.sha256(self.src.read_bytes()).hexdigest()
        result = trace_diagram(self.src, self.dst)
        audit = result["audit"]
        self.assertEqual(audit["status"], "PASS")
        self.assertEqual(audit["view_box"], [0, 0, 176, 108])
        self.assertGreaterEqual(audit["vector_element_count"], 2)
        self.assertEqual(audit["raster_node_count"], 0)
        self.assertEqual(audit["sha256"], hashlib.sha256(self.dst.read_bytes()).hexdigest())
        self.assertEqual(digest, hashlib.sha256(self.src.read_bytes()).hexdigest())

    def test_jpeg_cli_from_another_directory_and_no_skill_home(self):
        jpg = self.root / "项目.jpg"
        with Image.open(self.src) as im:
            im.save(jpg, "JPEG")
        env = dict(os.environ, FREE_SVG_HOME="intentional-relative-invalid-home", FREE_SVG_NO_SETUP="1")
        p = subprocess.run([sys.executable, "-m", "vectorstudio", "trace", str(jpg),
                            str(self.dst), "--input-kind", "diagram"], cwd=self.root,
                           capture_output=True, encoding="utf-8", env=env, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["audit"]["status"], "PASS")

    def test_existing_output_untouched_without_opt_in(self):
        self.dst.write_text("keep me")
        with self.assertRaises(FileExistsError):
            trace_diagram(self.src, self.dst)
        self.assertEqual(self.dst.read_text(), "keep me")

    def test_unsupported_format_creates_no_output(self):
        gif = self.root / "wrong.gif"
        with Image.open(self.src) as im:
            im.save(gif, "GIF")
        with self.assertRaises(ValueError):
            trace_diagram(gif, self.dst)
        self.assertFalse(self.dst.exists())

    def test_corrupt_input_creates_no_output(self):
        self.src.write_bytes(b"invalid input")
        with self.assertRaises(OSError):
            trace_diagram(self.src, self.dst)
        self.assertFalse(self.dst.exists())

    def test_cli_requires_diagram_confirmation(self):
        p = subprocess.run([sys.executable, "-m", "vectorstudio", "trace", str(self.src),
                            str(self.dst)], capture_output=True, text=True, timeout=15)
        self.assertEqual(p.returncode, 2)
        self.assertFalse(self.dst.exists())
