"""Checks the product's opt-in review contract, not the third-party OCR engine."""
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from vectorstudio.ocr import SCHEMA, _approved, _identity, apply, detect


class StubRuntime:
    def __init__(self):
        self.prepare_calls = 0

    def prepare(self, source, work, reviewed=None):
        self.prepare_calls += 1
        if reviewed:
            doc = json.loads(reviewed.read_text(encoding="utf-8"))
        else:
            doc = {**_identity(source), "text_elements": [
                {"content":"Auto OCR","id":"ocr-001","ocr_confidence":0.9,
                 "ocr_polygon":[[1,1],[12,1],[12,10],[1,10]]}
            ]}
        (work/"text-manifest.json").write_text(json.dumps(doc), encoding="utf-8")


class OCRReviewTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root/"source.png"
        Image.new("RGB",(32,24),"white").save(self.source)
        self.runtime = StubRuntime()

    def test_candidate_defaults_to_unapproved_and_never_modifies_source(self):
        raw = self.source.read_bytes()
        review = self.root/"review.json"
        summary = detect(self.source,review,self.runtime)
        doc = json.loads(review.read_text(encoding="utf-8"))
        self.assertFalse(doc["text_elements"][0]["approved"])
        self.assertEqual(doc["review_schema"],SCHEMA)
        self.assertEqual(summary["candidates"],1)
        self.assertEqual(self.source.read_bytes(),raw)
        self.assertFalse((self.root/"text-free.png").exists())

    def test_unapproved_and_wrong_source_do_not_start_export(self):
        review = self.root/"review.json"
        detect(self.source,review,self.runtime)
        target = self.root/"out.svg"
        with self.assertRaisesRegex(ValueError,"no labels approved"):
            apply(self.source,review,target,self.runtime)
        other = self.root/"other.png"
        Image.new("RGB",(32,24),"black").save(other)
        with self.assertRaisesRegex(ValueError,"does not match"):
            apply(other,review,target,self.runtime)
        self.assertEqual(self.runtime.prepare_calls,1)
        self.assertFalse(target.exists())

    def test_preserves_literal_edited_text_and_rejects_duplicate_ids(self):
        review = self.root/"review.json"
        detect(self.source,review,self.runtime)
        doc = json.loads(review.read_text(encoding="utf-8"))
        row = doc["text_elements"][0]
        row.update(approved=True, content="校对 α → β")
        self.assertEqual(_approved(doc,_identity(self.source))[0]["content"],"校对 α → β")
        doc["text_elements"].append(row.copy())
        with self.assertRaisesRegex(ValueError,"duplicate"):
            _approved(doc,_identity(self.source))

    def test_existing_outputs_never_overwritten(self):
        review = self.root/"review.json"
        review.write_text("do not overwrite",encoding="utf-8")
        with self.assertRaises(FileExistsError):
            detect(self.source,review,self.runtime)
        self.assertEqual(review.read_text(encoding="utf-8"),"do not overwrite")


if __name__ == "__main__":
    unittest.main()
