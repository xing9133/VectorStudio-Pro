"""Candidate detection with actual PNG/JPEG inputs and independent SVG rendering."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw
import resvg_py

NS = "{http://www.w3.org/2000/svg}"


def fixture():
    image = Image.new("RGB", (560, 400), "#f3f7f8")
    draw = ImageDraw.Draw(image)
    draw.rectangle((36, 41, 150, 109), fill="#1368af")
    draw.ellipse((207, 53, 328, 136), fill="#23945f")
    draw.ellipse((408, 53, 468, 113), fill="#6a259c")
    draw.polygon([(50, 330), (90, 183), (134, 330)], fill="#733545")
    draw.ellipse((190, 180, 301, 288), outline="#533354", width=7)
    draw.rounded_rectangle((349, 172, 486, 292), radius=40, fill="#415571")
    draw.rectangle((355, 320, 505, 365), fill="#185a99")
    draw.rectangle((430, 320, 505, 365), fill="#c72c4b")
    draw.rectangle((0, 10, 14, 67), fill="#050505")
    return image


class ShapeTests(unittest.TestCase):
    def run_cli(self, src, out, *, confirm=True):
        command = [sys.executable, "-X", "utf8", "-m", "vectorstudio", "shapes",
                   str(src), str(out)]
        if confirm:
            command.extend(["--input-kind", "diagram"])
        return subprocess.run(command, capture_output=True, encoding="utf-8", timeout=35)

    def test_native_shapes_png_and_jpg_with_color_and_geometry(self):
        for ext in ("png", "jpg"):
            with self.subTest(ext=ext), tempfile.TemporaryDirectory() as temp:
                src, out = (Path(temp) / name for name in ("图示." + ext, "候选.svg"))
                fixture().save(src, quality=94)
                before = hashlib.sha256(src.read_bytes()).digest()
                result = self.run_cli(src, out)
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["counts"], {"rect": 1, "ellipse": 1, "circle": 1})
                self.assertTrue(payload["review_required"])
                assert_svg = ET.parse(out)
                self.assertEqual(assert_svg.getroot().get("viewBox"), "0 0 560 400")
                rect, ellipse, circle = list(assert_svg.getroot().find(NS + "g"))
                self.assertEqual(rect.tag, NS + "rect")
                self.assertEqual((ellipse.tag, circle.tag), (NS + "ellipse", NS + "circle"))
                for attr, value in {"x": 36, "y": 41, "width": 115, "height": 69}.items():
                    self.assertAlmostEqual(float(rect.get(attr)), value, delta=2)
                for element, expected in ((ellipse, {"cx": 268, "cy": 95, "rx": 61, "ry": 42}),
                                          (circle, {"cx": 438.5, "cy": 83.5, "r": 30.5})):
                    for attr, value in expected.items():
                        self.assertAlmostEqual(float(element.get(attr)), value, delta=2)
                rendered = resvg_py.svg_to_bytes(svg_path=str(out))
                with Image.open(io.BytesIO(rendered)) as png:
                    rgba = png.convert("RGBA")
                    for point, expected in [((100, 70), (19, 104, 175)),
                                            ((270, 95), (35, 148, 95)),
                                            ((439, 84), (106, 37, 156))]:
                        pixel = rgba.getpixel(point)
                        self.assertEqual(pixel[3], 255)
                        self.assertLessEqual(max(abs(a-b) for a,b in zip(pixel[:3], expected)), 3)
                    for point in ((10, 10), (245, 187), (90, 300), (450, 340)):
                        self.assertEqual(rgba.getpixel(point)[3], 0)
                saved = out.read_bytes()
                self.assertNotEqual(self.run_cli(src, out).returncode, 0)
                self.assertEqual(out.read_bytes(), saved)
                self.assertEqual(hashlib.sha256(src.read_bytes()).digest(), before)

    def test_no_output_without_confirmation_or_when_no_shape_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            src, target = Path(temp) / "source.png", Path(temp) / "output.svg"
            blank = Image.new("RGB", (180, 140), "white")
            ImageDraw.Draw(blank).ellipse((24, 24, 100, 110), outline="black", width=4)
            blank.save(src)
            self.assertNotEqual(self.run_cli(src, target, confirm=False).returncode, 0)
            result = self.run_cli(src, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["candidates"], 0)
            self.assertFalse(target.exists())

    def test_transparent_background_and_holes_are_handled_conservatively(self):
        with tempfile.TemporaryDirectory() as temp:
            src, target = Path(temp) / "alpha.png", Path(temp) / "output.svg"
            picture = Image.new("RGBA", (280, 180), (7, 12, 20, 0))
            draw = ImageDraw.Draw(picture)
            draw.rectangle((18, 20, 118, 150), fill="#2e487a")
            draw.ellipse((141, 34, 249, 142), fill="#163f65")
            draw.ellipse((189, 81, 201, 93), fill=(0, 0, 0, 0))
            picture.save(src)
            result = self.run_cli(src, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["counts"], {"rect": 1})

    def test_nonuniform_border_returns_no_suggestions(self):
        with tempfile.TemporaryDirectory() as temp:
            src, target = Path(temp) / "source.png", Path(temp) / "output.svg"
            picture = Image.new("RGB", (140, 140), "white")
            draw = ImageDraw.Draw(picture)
            draw.rectangle((0, 0, 30, 139), fill="#3d5991")
            draw.rectangle((52, 50, 110, 105), fill="black")
            picture.save(src)
            result = self.run_cli(src, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["reason"], "nonuniform_border")
            self.assertFalse(target.exists())
