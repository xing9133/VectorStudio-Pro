"""Tests run the actual structured exporter, and open/render a subsequent edit."""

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

from vectorstudio.compose import compose_diagram
from vectorstudio.labels import SCHEMA

NS = "{http://www.w3.org/2000/svg}"


def setup(folder):
    source, manifest, output = [folder / name for name in ("说明.png", "校对.json", "组合.svg")]
    image = Image.new("RGB", (560, 300), "white")
    draw = ImageDraw.Draw(image)
    ink = "#262435"
    draw.rounded_rectangle((52, 52, 201, 143), radius=13, fill="#eeafc3", outline=ink, width=4)
    draw.rounded_rectangle((343, 52, 505, 143), radius=13, fill="#acd8ed", outline=ink, width=4)
    draw.line([(201, 97), (303, 97)], fill=ink, width=4)
    draw.line([(303, 79), (343, 97), (303, 115), (303, 79)], fill=ink, width=4)
    draw.text((95, 90), "UNREVIEWED", fill=ink)
    draw.ellipse((50, 223, 150, 282), outline="#206354", width=4)
    draw.line([(290, 238), (305, 244), (293, 250)], fill="#456bbd", width=2)
    image.save(source)
    before = source.read_bytes()
    data = {"schema": SCHEMA, "reviewed": True,
            "source": {"sha256": hashlib.sha256(before).hexdigest(), "width": 560, "height": 300},
            "labels": [{"text": "Verified", "box": [91, 90, 88, 19]}]}
    manifest.write_text(json.dumps(data), encoding="utf-8")
    return source, manifest, output, before, data


def render(path):
    with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(path)))) as png:
        return png.convert("RGBA")


class ComposeTests(unittest.TestCase):
    def test_cli_composes_native_objects_and_text_edit_without_source_redraw(self):
        with tempfile.TemporaryDirectory() as work:
            source, manifest, output, before, data = setup(Path(work))
            command = [sys.executable, "-X", "utf8", "-m", "vectorstudio", "compose",
                       str(source), str(manifest), str(output)]
            blocked = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=45)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertFalse(output.exists())
            result = subprocess.run(command + ["--input-kind", "diagram"], capture_output=True,
                                    encoding="utf-8", timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["mode"], "structured-only")
            self.assertEqual(payload["linked_candidates"], 1)
            self.assertEqual(payload["labels"], 1)
            self.assertFalse(payload["complete_trace"])
            self.assertTrue(payload["shape_review_required"])
            assembled = ET.parse(output)
            root = assembled.getroot()
            self.assertEqual(root.get("viewBox"), "0 0 560 300")
            self.assertEqual(root.get("data-vs-source-sha256"), data["source"]["sha256"])
            groups = [group.get("id") for group in root.findall(NS + "g")]
            self.assertEqual(groups, ["vs-shape-candidates", "vs-reviewed-labels"])
            self.assertEqual(root.findall(".//" + NS + "image"), [])
            texts = root.findall(".//" + NS + "text")
            self.assertEqual([text.text for text in texts], ["Verified"])
            arrows = root.findall(".//" + NS + "path")
            self.assertEqual([edge.get("data-vs-shape") for edge in arrows], ["outlined-arrow"])
            self.assertNotIn("UNREVIEWED", output.read_text(encoding="utf-8"))
            original_render = render(output)
            self.assertEqual(original_render.getpixel((300, 245))[3], 0)
            self.assertEqual(original_render.getpixel((68, 72))[3], 255)
            self.assertEqual(original_render.getpixel((68, 173))[3], 0)

            node = root.find(".//" + NS + "rect")
            node.set("y", "155")
            texts[0].text = "Edited native text"
            texts[0].set("x", "230")
            texts[0].set("y", "270")
            edited = Path(work) / "edited.svg"
            assembled.write(edited, encoding="utf-8", xml_declaration=True)
            updated = render(edited)
            self.assertEqual(updated.getpixel((68, 72))[3], 0)
            self.assertEqual(updated.getpixel((68, 173))[3], 255)
            text_area = (228, 253, 350, 272)
            self.assertIsNone(original_render.getchannel("A").crop(text_area).getbbox())
            self.assertIsNotNone(updated.getchannel("A").crop(text_area).getbbox())
            self.assertEqual([text.text for text in ET.parse(edited).findall(".//" + NS + "text")],
                             ["Edited native text"])
            self.assertEqual(source.read_bytes(), before)
            with self.assertRaises(FileExistsError):
                compose_diagram(source, manifest, output)

    def test_compose_refuses_unreviewed_or_mismatched_labels(self):
        with tempfile.TemporaryDirectory() as work:
            source, manifest, output, before, data = setup(Path(work))
            data["reviewed"] = False
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Review and correct"):
                compose_diagram(source, manifest, output)
            data["reviewed"] = True
            data["source"]["sha256"] = "a" * 64
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not match"):
                compose_diagram(source, manifest, output)
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(), before)

    def test_compose_does_not_fall_back_to_an_underlay_when_shapes_are_missing(self):
        with tempfile.TemporaryDirectory() as work:
            source, manifest, output = [Path(work) / name for name in ("plain.png", "plain.json", "result.svg")]
            Image.new("RGB", (220, 120), "white").save(source)
            before = source.read_bytes()
            manifest.write_text(json.dumps(
                {"schema": SCHEMA, "reviewed": True,
                 "source": {"sha256": hashlib.sha256(before).hexdigest(), "width": 220, "height": 120},
                 "labels": [{"text": "Manual label", "box": [30, 22, 100, 20]}]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "No recognizable graphic candidates"):
                compose_diagram(source, manifest, output)
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(), before)
