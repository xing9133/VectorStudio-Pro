import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

from vectorstudio.labels import SCHEMA, export_label_layer


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bilingual_fixture(pic):
    image = Image.new("RGB", (720, 250), "white")
    font = ImageFont.truetype(os.environ.get("VECTORSTUDIO_OCR_FONT",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), 58, index=2)
    draw = ImageDraw.Draw(image)
    draw.text((38, 25), "离线测试", font=font, fill="black")
    draw.text((38, 135), "Pipeline Review", font=font, fill="black")
    image.save(pic)


class LabelLayerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.image = self.root / "图示.png"
        Image.new("RGB", (300, 160), "white").save(self.image)
        self.manifest = self.root / "review.json"
        self.svg = self.root / "layer.svg"
        self.data = {"schema": SCHEMA, "reviewed": True,
                     "source": {"sha256": fingerprint(self.image), "width": 300, "height": 160},
                     "labels": [{"text": "离线 <审核> & Review", "box": [12, 30, 200, 30]}]}

    def write_manifest(self):
        self.manifest.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

    def test_native_svg_text_escapes_xml_without_altering_source(self):
        self.write_manifest()
        self.assertEqual(export_label_layer(self.image, self.manifest, self.svg)["labels"], 1)
        root = ET.parse(self.svg).getroot()
        text = root.find(".//{http://www.w3.org/2000/svg}text")
        self.assertEqual(text.text, "离线 <审核> & Review")
        self.assertEqual(text.get("id"), "vs-label-1")
        self.assertEqual(root.get("viewBox"), "0 0 300 160")
        self.assertEqual(fingerprint(self.image), self.data["source"]["sha256"])
        self.assertIsNone(root.find(".//{http://www.w3.org/2000/svg}image"))
        with self.assertRaises(FileExistsError):
            export_label_layer(self.image, self.manifest, self.svg)

    def test_rejects_unreviewed_and_source_mismatch(self):
        self.data["reviewed"] = False
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "Review and correct"):
            export_label_layer(self.image, self.manifest, self.svg)
        self.data["reviewed"] = True
        self.write_manifest()
        Image.new("RGB", (300, 160), "blue").save(self.image)
        with self.assertRaisesRegex(ValueError, "does not match"):
            export_label_layer(self.image, self.manifest, self.svg)
        self.assertFalse(self.svg.exists())

    def test_rejects_invalid_boxes_and_control_characters(self):
        for label in ({"text": "bad", "box": [12, 30, 400, 30]},
                      {"text": "bad\x00", "box": [12, 30, 200, 30]}):
            with self.subTest(label=label):
                self.data["labels"] = [label]
                self.write_manifest()
                with self.assertRaises(ValueError):
                    export_label_layer(self.image, self.manifest, self.svg)
                self.assertFalse(self.svg.exists())


@unittest.skipUnless(os.environ.get("VECTORSTUDIO_OCR_TEST") == "1", "needs local OCR data/fonts")
class ActualOcr(unittest.TestCase):
    def test_bilingual_recognition_review_and_cli_export(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pic, meta, svg = (root / name for name in ("source.png", "scan.json", "label.svg"))
            bilingual_fixture(pic)
            before = fingerprint(pic)
            cmd = [sys.executable, "-X", "utf8", "-m", "vectorstudio"]
            args = ["ocr", str(pic), str(meta), "--lang", "chi_sim+eng", "--input-kind", "diagram"]
            if data := os.environ.get("VECTORSTUDIO_TEST_TESSDATA"):
                args.extend(["--tessdata", data])
            result = subprocess.run(cmd + args, capture_output=True, encoding="utf-8", timeout=100)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(meta.read_text(encoding="utf-8"))
            self.assertFalse(payload["reviewed"])
            text = " ".join(value["text"] for value in payload["labels"])
            self.assertIn("离线测试", "".join(text.split()), text)
            self.assertIn("pipeline", text.lower())
            self.assertIn("review", text.lower())
            self.assertEqual(payload["source"]["sha256"], before)
            payload["reviewed"] = True
            payload["labels"][0]["text"] = "人工校正"
            meta.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            args = ["text-layer", str(pic), str(meta), str(svg), "--input-kind", "diagram"]
            result = subprocess.run(cmd + args, capture_output=True, encoding="utf-8", timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            nodes = ET.parse(svg).findall(".//{http://www.w3.org/2000/svg}text")
            self.assertEqual(nodes[0].text, "人工校正")
            self.assertEqual(len(nodes), len(payload["labels"]))
            self.assertEqual(fingerprint(pic), before)

    def test_regions_preserve_source_coordinates_and_require_review(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            pic, meta, svg = [folder / f"源.{suffix}" for suffix in ("png", "json", "svg")]
            bilingual_fixture(pic)
            with Image.open(pic) as current:
                src = current.copy()
            image = Image.new("RGB", (720, 340), "white")
            image.paste(src, (0, 0))
            font = ImageFont.truetype(os.environ.get("VECTORSTUDIO_OCR_FONT",
                       "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), 40, index=2)
            ImageDraw.Draw(image).text((38, 268), "EXCLUDED", font=font, fill="black")
            image.save(pic)
            before = fingerprint(pic)
            cmd = [sys.executable, "-X", "utf8", "-m", "vectorstudio"]
            args = ["ocr", str(pic), str(meta), "--input-kind", "diagram", "--lang", "chi_sim+eng",
                    "--region", "25,20,420,100", "--region", "25,126,650,100"]
            if data := os.environ.get("VECTORSTUDIO_TEST_TESSDATA"):
                args.extend(["--tessdata", data])
            ran = subprocess.run(cmd + args, capture_output=True, encoding="utf-8", timeout=100)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            data = json.loads(meta.read_text(encoding="utf-8"))
            self.assertFalse(data["reviewed"])
            self.assertEqual(data["source"]["sha256"], before)
            self.assertEqual(data["regions"], [[25, 20, 420, 100], [25, 126, 650, 100]])
            labels = data["labels"]
            text = " ".join(label["text"] for label in labels)
            self.assertIn("离线测试", "".join(text.split()))
            self.assertIn("pipeline", text.lower())
            self.assertNotIn("excluded", text.lower())
            for label in labels:
                x, y, w, h = label["box"]
                self.assertTrue(any(rx <= x < x+w <= rx+rw and ry <= y < y+h <= ry+rh
                                    for rx, ry, rw, rh in data["regions"]), label)
            with self.assertRaises(ValueError):
                export_label_layer(pic, meta, svg)
            data["reviewed"] = True
            meta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            export_label_layer(pic, meta, svg)
            nodes = ET.parse(svg).findall(".//{http://www.w3.org/2000/svg}text")
            self.assertEqual(len(nodes), len(labels))
            self.assertEqual([int(n.get("x")) for n in nodes], [label["box"][0] for label in labels])
            self.assertEqual(fingerprint(pic), before)


class RegionValidation(unittest.TestCase):
    def test_refuses_overlap_out_of_bounds_and_limits_before_scanning(self):
        from vectorstudio.labels import validate_regions
        valid = [(0, 0, 10, 10), (10, 0, 10, 10)]
        self.assertEqual(validate_regions(valid, (25, 25)), valid)
        for boxes in [[(0, 0, 20, 20), (16, 16, 8, 8)], [(21, 18, 8, 8)],
                      [(-1, 0, 16, 20)], [(0, 0, 7, 30)], [(False, 0, 10, 10)],
                      [(0, 0, 8, 8)] * 17]:
            with self.subTest(boxes=boxes), self.assertRaises(ValueError):
                validate_regions(boxes, (25, 25))
