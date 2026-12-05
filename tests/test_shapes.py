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
    draw.ellipse((190, 180, 301, 288), fill="#533354")
    draw.ellipse((210, 189, 292, 280), fill="#f3f7f8")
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
            draw = ImageDraw.Draw(blank)
            draw.ellipse((24, 24, 100, 110), outline="black", width=4)
            draw.rectangle((20, 57, 31, 77), fill="white")  # not a closed outline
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

    def test_outlines_preserve_holes_with_native_strokes(self):
        for ext in ("png", "jpg"):
            with self.subTest(ext=ext), tempfile.TemporaryDirectory() as temp:
                src, target = Path(temp) / ("outlined." + ext), Path(temp) / "shapes.svg"
                image = Image.new("RGB", (660, 390), "white")
                draw = ImageDraw.Draw(image)
                draw.rectangle((34, 41, 162, 138), outline="#346594", width=7)
                draw.ellipse((222, 41, 374, 152), outline="#8d346a", width=8)
                draw.ellipse((450, 53, 535, 138), outline="#336331", width=6)
                draw.rectangle((67, 82, 99, 86), fill="#4b5871")  # not part of the stroke
                draw.rectangle((53, 210, 192, 328), outline="#62385a", width=9)
                draw.rectangle((53, 259, 70, 277), fill="white")  # broken outline
                draw.rectangle((294, 213, 458, 340), fill="#285c78")
                draw.rectangle((315, 235, 362, 280), fill="white")
                draw.rectangle((388, 238, 433, 316), fill="white")  # two holes
                image.save(src, quality=95)
                before = src.read_bytes()
                result = self.run_cli(src, target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["counts"],
                                 {"rect": 1, "ellipse": 1, "circle": 1})
                shapes = list(ET.parse(target).getroot().find(NS + "g"))
                self.assertEqual([item.tag for item in shapes],
                                 [NS + "rect", NS + "ellipse", NS + "circle"])
                for element, width in zip(shapes, (7, 8, 6)):
                    self.assertEqual(element.get("fill"), "none")
                    self.assertAlmostEqual(float(element.get("stroke-width")), width, delta=1)
                with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(target)))) as png:
                    alpha = png.convert("RGBA").getchannel("A")
                    for point in ((90, 43), (300, 43), (492, 56)):
                        self.assertGreaterEqual(alpha.getpixel(point), 200)
                    for point in ((80, 85), (300, 96), (493, 96), (90, 212), (300, 213)):
                        self.assertEqual(alpha.getpixel(point), 0)
                self.assertEqual(src.read_bytes(), before)

    def test_cardinal_line_and_arrow_candidates_render_and_reject_ambiguous_marks(self):
        for ext in ("png", "jpg"):
            with self.subTest(ext=ext), tempfile.TemporaryDirectory() as temp:
                src, target = Path(temp) / ("flow." + ext), Path(temp) / "flow.svg"
                img = Image.new("RGB", (720, 580), "white")
                d = ImageDraw.Draw(img)
                d.rectangle((42, 29, 167, 34), fill="#225685")
                d.rectangle((222, 30, 228, 145), fill="#226c68")
                right = [(0, 11), (77, 11), (77, 0), (105, 14),
                         (77, 28), (77, 17), (0, 17)]
                for x, y, orientation in [(35, 176, "right"), (235, 176, "left"),
                                          (421, 113, "down"), (550, 116, "up")]:
                    pts = []
                    for a, b in right:
                        da, db = {"right": (a, b), "left": (105 - a, b),
                                  "down": (b, a), "up": (b, 105 - a)}[orientation]
                        pts.append((x + da, y + db))
                    d.polygon(pts, fill="#914850")
                # Reject crossing and attached strokes, short text, and long lines interrupted
                # by a dense comb that could otherwise resemble a shaft.
                d.rectangle((56, 301, 171, 307), fill="#28354a")
                d.rectangle((109, 277, 115, 330), fill="#28354a")
                d.rectangle((232, 279, 291, 322), outline="#28354a", width=4)
                d.rectangle((292, 297, 402, 302), fill="#28354a")
                d.rectangle((435, 301, 573, 307), fill="#28354a")
                for x in range(439, 571, 10):
                    d.rectangle((x, 288, x+3, 324), fill="#28354a")
                d.text((48, 409), "Flow chart", fill="#222222")
                # A symmetric two-head arrow must not resolve to either direction.
                d.polygon([(197,430),(227,412),(227,426),(287,426),(287,412),(317,430),
                           (287,448),(287,434),(227,434),(227,448)], fill="#914850")
                img.save(src, quality=95, subsampling=0)
                original = src.read_bytes()
                result = self.run_cli(src, target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["counts"], {"line": 2, "arrow": 4})
                nodes = list(ET.parse(target).getroot().find(NS + "g"))
                self.assertEqual([el.tag for el in nodes], [NS+"line"]*2 + [NS+"polygon"]*4)
                self.assertEqual(src.read_bytes(), original)
                horizontal, vertical = nodes[:2]
                self.assertAlmostEqual(float(horizontal.get("y1")), 32, delta=1)
                self.assertAlmostEqual(float(vertical.get("x1")), 225.5, delta=1)
                with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(target)))) as png:
                    alpha = png.convert("RGBA").getchannel("A")
                    for pt in ((90, 31), (225, 55), (116, 181), (261, 181),
                               (426, 195), (555, 142), (133, 190), (242, 190),
                               (435, 211), (564, 122)):
                        self.assertGreaterEqual(alpha.getpixel(pt), 155, pt)
                    for pt in ((108, 178), (271, 178), (423, 187), (552, 154),
                               (100, 303), (258, 280), (329, 300),
                               (529, 303), (51, 410), (267, 430)):
                        self.assertEqual(alpha.getpixel(pt), 0, pt)

    def test_unambiguous_line_and_arrow_associate_two_shape_ids(self):
        for ext in ("png", "jpg"):
            with self.subTest(ext=ext), tempfile.TemporaryDirectory() as temp:
                src, target = Path(temp) / ("nodes." + ext), Path(temp) / "layer.svg"
                img = Image.new("RGB", (500, 495), "white")
                d = ImageDraw.Draw(img)
                d.rectangle((30, 37, 117, 111), fill="#355663")
                d.rectangle((123, 71, 221, 77), fill="#345275")
                d.ellipse((227, 38, 306, 110), fill="#942461")
                d.rectangle((39, 190, 130, 246), outline="#448633", width=7)
                pts = [(0, 11), (77, 11), (77, 0), (105, 14),
                       (77, 28), (77, 17), (0, 17)]
                d.polygon([(70 + b, 252 + a) for a, b in pts], fill="#914850")
                d.ellipse((54, 363, 114, 423), fill="#455248")
                # Near a corner, not an eligible facing attachment.
                d.rectangle((316, 91, 423, 97), fill="#395363")
                img.save(src, quality=95)
                before = src.read_bytes()

                result = self.run_cli(src, target)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["linked_candidates"], 2)
                nodes = list(ET.parse(target).getroot().find(NS + "g"))
                by_id = {node.get("id"): node for node in nodes}
                edges = [node for node in nodes if node.tag in (NS + "line", NS + "polygon")]
                self.assertEqual(len(edges), 3)
                linked_line, loose_line, linked_arrow = edges
                for edge, kinds in ((linked_line, ("rect", "ellipse")),
                                    (linked_arrow, ("rect", "circle"))):
                    start, finish = (by_id[edge.get(key)] for key in ("data-vs-from", "data-vs-to"))
                    self.assertEqual((start.tag, finish.tag), tuple(NS + kind for kind in kinds))
                self.assertIsNone(loose_line.get("data-vs-from"))
                self.assertIsNone(loose_line.get("data-vs-to"))
                self.assertEqual(src.read_bytes(), before)
                with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(target)))) as png:
                    alpha = png.convert("RGBA").getchannel("A")
                    # Suggestions do not move endpoints or fill the original gaps.
                    self.assertEqual(alpha.getpixel((120, 74)), 0)
                    self.assertEqual(alpha.getpixel((84, 249)), 0)
                    self.assertEqual(alpha.getpixel((84, 296)), 255)

    def test_ambiguous_nearby_shapes_are_not_forcibly_linked(self):
        with tempfile.TemporaryDirectory() as temp:
            src, out = Path(temp) / "nested.png", Path(temp) / "layer.svg"
            img = Image.new("RGB", (350, 165), "white")
            d = ImageDraw.Draw(img)
            d.rectangle((35, 25, 133, 140), outline="#184625", width=3)
            d.rectangle((45, 32, 126, 133), outline="#943c51", width=3)
            d.rectangle((138, 78, 225, 83), fill="#1b4473")
            d.rectangle((231, 48, 315, 114), fill="#326443")
            img.save(src)
            result = self.run_cli(src, out)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["counts"], {"rect": 3, "line": 1})
            self.assertEqual(payload["linked_candidates"], 0)
            line = ET.parse(out).find(".//" + NS + "line")
            self.assertIsNone(line.get("data-vs-from"))
            self.assertIsNone(line.get("data-vs-to"))

    def test_corner_alignment_does_not_count_as_a_facing_attachment(self):
        with tempfile.TemporaryDirectory() as temp:
            src, out = Path(temp) / "corners.png", Path(temp) / "layer.svg"
            img = Image.new("RGB", (365, 180), "white")
            d = ImageDraw.Draw(img)
            d.rectangle((27, 39, 119, 132), fill="#184625")
            d.rectangle((125, 43, 227, 48), fill="#1b4473")
            d.rectangle((234, 20, 324, 74), fill="#326443")
            img.save(src)
            result = self.run_cli(src, out)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["counts"], {"rect": 2, "line": 1})
            self.assertEqual(payload["linked_candidates"], 0)
            line = ET.parse(out).find(".//" + NS + "line")
            self.assertIsNone(line.get("data-vs-from"))

    def test_colored_nodes_survive_touching_ink_and_internal_text(self):
        for ext in ("png", "jpg"):
            with self.subTest(ext=ext), tempfile.TemporaryDirectory() as temp:
                src, out = Path(temp) / ("diagram." + ext), Path(temp) / "shapes.svg"
                pic = Image.new("RGB", (610, 440), "#fcfcfc")
                d = ImageDraw.Draw(pic)
                ink = "#252541"
                d.rounded_rectangle((38, 46, 224, 145), radius=19,
                                    fill="#fac2cf", outline=ink, width=4)
                d.text((84, 91), "First step", fill=ink)
                d.line([(145, 144), (145, 197), (187, 197)], fill=ink, width=4)
                d.polygon([(302, 184), (423, 262), (302, 340), (181, 262)],
                          fill="#f7ec76", outline=ink, width=4)
                d.text((276, 256), "Decision", fill=ink)
                d.line([(187, 197), (187, 261), (180, 261)], fill=ink, width=4)
                d.rounded_rectangle((458, 48, 580, 152), radius=16,
                                    fill="#ace7aa", outline=ink, width=4)
                d.rectangle((450, 88, 478, 126), fill="#fcfcfc")  # open / clipped contour
                d.polygon([(480, 205), (580, 205), (548, 325), (448, 325)],
                          fill="#aac9ee", outline=ink, width=4)  # not a diamond
                pic.save(src, quality=95, subsampling=0)
                before = src.read_bytes()
                result = self.run_cli(src, out)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["counts"],
                                 {"rounded_rect": 1, "diamond": 1})
                rounded, diamond = list(ET.parse(out).getroot().find(NS + "g"))
                self.assertEqual(rounded.tag, NS+"rect")
                self.assertGreater(float(rounded.get("rx")), 9)
                self.assertEqual(diamond.tag, NS+"polygon")
                self.assertEqual(diamond.get("data-vs-shape"), "diamond")
                for node in (rounded, diamond):
                    self.assertGreaterEqual(float(node.get("stroke-width")), 2)
                    self.assertEqual(node.get("stroke")[:2], "#2")
                with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(out)))) as rendered:
                    rgba = rendered.convert("RGBA")
                    self.assertGreater(rgba.getpixel((133, 88))[0], 230)
                    self.assertGreater(rgba.getpixel((299, 240))[1], 210)
                    for x, y in ((39, 48), (145, 174), (518, 115), (530, 270)):
                        self.assertEqual(rgba.getpixel((x, y))[3], 0)
                self.assertEqual(src.read_bytes(), before)

    def test_attached_outline_arrows_preserve_hollow_heads_and_direction(self):
        for ext in ("png", "jpg"):
            with self.subTest(ext=ext), tempfile.TemporaryDirectory() as temp:
                src, out = Path(temp) / ("links." + ext), Path(temp) / "layer.svg"
                im = Image.new("RGB", (505, 480), "white")
                d = ImageDraw.Draw(im)
                ink = "#262435"
                for low, high in [(40, 120), (182, 262), (324, 404)]:
                    d.rounded_rectangle((35, low, 172, high), 12, fill="#eeafc3", outline=ink, width=4)
                    d.rounded_rectangle((321, low, 463, high), 12, fill="#acd8ed", outline=ink, width=4)
                # Right-facing, attached arrow; nearby caption is not part of the stroke.
                d.line([(172, 80), (282, 80)], fill=ink, width=4)
                d.line([(282, 60), (321, 80), (282, 100), (282, 60)], fill=ink, width=4)
                d.text((217, 59), "Yes", fill=ink)
                # Left-facing, attached arrow; verify metadata direction independently of ID order.
                d.line([(321, 222), (214, 222)], fill=ink, width=4)
                d.line([(214, 202), (172, 222), (214, 242), (214, 202)], fill=ink, width=4)
                # T-junction between facing nodes: no head, so no suggestion.
                d.line([(172, 364), (321, 364)], fill=ink, width=4)
                d.line([(282, 344), (282, 384)], fill=ink, width=4)
                im.save(src, quality=95, subsampling=0)
                before = src.read_bytes()
                result = self.run_cli(src, out)
                self.assertEqual(result.returncode, 0, result.stderr)
                value = json.loads(result.stdout)
                self.assertEqual(value["counts"], {"rounded_rect": 6, "arrow": 2})
                self.assertEqual(value["linked_candidates"], 2)
                root = ET.parse(out)
                edges = [e for e in root.findall(".//" + NS + "path")
                         if e.get("data-vs-shape") == "outlined-arrow"]
                self.assertEqual(len(edges), 2)
                nodes = {el.get("id"): el for el in root.findall(".//" + NS + "rect")}
                self.assertLess(float(nodes[edges[0].get("data-vs-from")].get("x")),
                                float(nodes[edges[0].get("data-vs-to")].get("x")))
                self.assertGreater(float(nodes[edges[1].get("data-vs-from")].get("x")),
                                   float(nodes[edges[1].get("data-vs-to")].get("x")))
                with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(out)))) as img:
                    alpha = img.convert("RGBA").getchannel("A")
                    for pt in ((216, 80), (248, 222)):
                        self.assertGreater(alpha.getpixel(pt), 110)
                    for pt in ((298, 81), (194, 223), (274, 364)):
                        self.assertEqual(alpha.getpixel(pt), 0)
                self.assertEqual(src.read_bytes(), before)
