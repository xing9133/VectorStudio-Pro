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
