"""Tests reviewed text restoration with the selected actual local geometry engine."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

from vectorstudio import ocr
from vectorstudio.cell_engine import LocalCellRuntime


class ManualLabelTests(unittest.TestCase):
    def test_missing_label_added_unapproved_and_requires_refit(self):
        doc = {"review_schema":ocr.SCHEMA,"source_canvas":{"width":200,"height":100},
               "source_sha256":"fixture","text_elements":[]}
        identity = {k:doc[k] for k in ("source_canvas","source_sha256")}
        row=ocr.add_manual_label(doc,"NF-κB",(10,20,80,30))
        self.assertFalse(row["approved"])
        with self.assertRaisesRegex(ValueError,"no labels approved"):
            ocr._approved(doc,identity)
        row["approved"]=True
        self.assertTrue(ocr._approved(doc,identity)[0]["refit"])
        self.assertEqual(ocr._approved(doc,identity)[0]["content"],"NF-κB")
        with self.assertRaises(ValueError):
            ocr.add_manual_label(doc,"bad",(190,90,20,20))
        second=ocr.add_manual_label(doc,"ATP8A1",(10,60,80,25))
        self.assertNotEqual(row["id"],second["id"])


@unittest.skipUnless(os.environ.get("VECTORSTUDIO_DUAL_OCR_TEST")=="1",
                     "requires both separately provisioned upstream runtimes")
class RealDualOCR(unittest.TestCase):
    def test_real_rapidocr_cell_precision_and_editable_text(self):
        import io
        import resvg_py
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            src,review,out=p/"source.png",p/"review.json",p/"restored.svg"
            image=Image.new("RGB",(640,400),"white")
            draw=ImageDraw.Draw(image)
            font=ImageFont.truetype("DejaVuSans.ttf",44)
            draw.text((55,40),"Pathway",fill="black",font=font)
            draw.rounded_rectangle((45,160,290,320),radius=28,fill="#6aa2d1")
            draw.ellipse((340,160,560,320),fill="#df9c58")
            image.save(src)
            before=hashlib.sha256(src.read_bytes()).hexdigest()
            home=Path(os.environ["FREE_SVG_HOME"])
            runtime=ocr.LocalRuntime(os.environ["VECTORSTUDIO_FREE_CHECKOUT"],home,
                                     home/"venvs/free-svg/bin/python")
            cell=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],
                                  os.environ["VECTORSTUDIO_CELL_PYTHON"])
            ocr.detect(src,review,runtime)
            doc=ocr._json(review)
            self.assertTrue(doc["text_elements"],"RapidOCR must actually detect a label")
            detected=next((r for r in doc["text_elements"] if "pathway" in r["content"].casefold()),None)
            self.assertIsNotNone(detected,doc["text_elements"])
            detected.update(content="NF-κB",approved=True)
            ocr._write_json(review,doc)
            result=ocr.apply(src,review,out,runtime,engine="cell-precision",cell_runtime=cell)
            self.assertEqual(result["engine"],"cell-precision")
            self.assertEqual(result["restored_labels"],1)
            root=ET.parse(out).getroot()
            self.assertEqual(["".join(t.itertext()) for t in root.iter(ocr.SVG+"text")],["NF-κB"])
            self.assertFalse(list(root.iter(ocr.SVG+"image")))
            with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(out)))) as render:
                self.assertEqual(render.size,(640,400))
                rgb=render.convert("RGB")
                for point,expected in [((150,230),(106,162,209)),((450,240),(223,156,88))]:
                    self.assertLessEqual(max(abs(a-b) for a,b in zip(rgb.getpixel(point),expected)),12)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),before)
            fused=p/"fused.svg"
            stats=ocr.apply(src,review,fused,runtime,engine="auto-fusion",cell_runtime=cell)
            self.assertEqual(len(stats["fusion"]["candidates"]),4)
            self.assertEqual(["".join(t.itertext()) for t in ET.parse(fused).iter(ocr.SVG+"text")],["NF-κB"])
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),before)


    def test_actual_tiled_detection_and_protected_refit(self):
        from vectorstudio.tiled_ocr import detect_tiled
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);src=p/"source.png";review=p/"review.json"
            img=Image.new("RGB",(1600,600),"white")
            d=ImageDraw.Draw(img);font=ImageFont.truetype("DejaVuSans.ttf",42)
            # Both labels appear in the overlap; the third is in a single tile.
            d.text((650,100),"Pathway",font=font,fill="black")
            d.text((110,300),"COL7A1",font=font,fill="black")
            d.text((1240,350),"ETV4",font=font,fill="black")
            img.save(src)
            home=Path(os.environ["FREE_SVG_HOME"])
            rt=ocr.LocalRuntime(os.environ["VECTORSTUDIO_FREE_CHECKOUT"],home,home/"venvs/free-svg/bin/python")
            result=detect_tiled(src,review,rt)
            self.assertEqual(result["tiles"],2)
            doc=ocr._json(review);rows=doc["text_elements"]
            self.assertTrue(all(not r["approved"] for r in rows))
            pathway=[r for r in rows if "pathway" in r["content"].casefold()]
            self.assertEqual(len(pathway),1,rows)
            self.assertTrue(600<min(x for x,y in pathway[0]["ocr_polygon"])<800)
            pathway[0].update(content="NF-κB",approved=True)
            ocr._write_json(review,doc)
            cell=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
            out=p/"restored.svg"
            r=ocr.apply(src,review,out,rt,engine="cell-precision-64",cell_runtime=cell,protect_outside=True)
            self.assertEqual(r["restored_labels"],1)
            self.assertTrue(r["mask_protection"]["outside_pixels_equal_source"])
            self.assertEqual(["".join(t.itertext()) for t in ET.parse(out).iter(ocr.SVG+"text")],["NF-κB"])
