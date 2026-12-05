from pathlib import Path
import tempfile
import unittest
from PIL import Image,ImageDraw
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.region_patch import replace_region,outside_equal

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><rect id="bg" width="200" height="120" fill="white"/><rect id="bad" x="20" y="20" width="40" height="40" fill="red"/><circle id="keep" cx="155" cy="60" r="15" fill="blue"/><text id="label" x="135" y="100">NF-κB</text></svg>'

class RegionPatchTests(unittest.TestCase):
    def fixture(self,tmp):
        p=Path(tmp)/"in.svg";p.write_text(SVG,encoding="utf-8")
        doc=SVGDocument(p);original=doc.preview().copy()
        d=ImageDraw.Draw(original)
        d.rectangle((15,15,65,65),fill="white")
        d.ellipse((20,20,60,60),fill="#159a44")
        return doc,original

    def test_real_local_trace_replaces_only_selected_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc,original=self.fixture(tmp)
            before=doc.preview();state=xml(doc.root)
            group=replace_region(doc,original,["bad"],(15,15,65,65))
            after=doc.preview()
            self.assertTrue(outside_equal(before,after,(15,15,65,65)))
            self.assertNotIn("bad",doc.nodes)
            self.assertIn(group,doc.nodes)
            self.assertIn("keep",doc.nodes)
            self.assertEqual(doc.nodes["label"].text,"NF-κB")
            pixel=after.getpixel((40,40))
            self.assertGreater(pixel[1],pixel[0])
            doc.export(Path(tmp)/"out.svg")
            doc.undo();self.assertEqual(xml(doc.root),state)
            doc.redo();self.assertIn(group,doc.nodes)

    def test_auto_repair_improves_and_rejects_unnecessary_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc,original=self.fixture(tmp);report={}
            before=doc.preview()
            group=replace_region(doc,original,["bad"],(15,15,65,65),auto=True,report=report)
            self.assertIn(group,doc.nodes)
            self.assertLess(report["after_loss"],report["before_loss"])
            self.assertTrue(outside_equal(before,doc.preview(),(15,15,65,65)))
            self.assertEqual(len(report["fusion"]["candidates"]),2)
            state=xml(doc.root)
            # Exact current render is the reference, so no patch can improve it.
            with self.assertRaisesRegex(ValueError,"did not improve"):
                replace_region(doc,doc.preview(),[group],(15,15,65,65),auto=True)
            self.assertEqual(xml(doc.root),state)

    def test_guarded_rejections_do_not_modify_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc,original=self.fixture(tmp)
            state=xml(doc.root)
            for keys,box in ((["bad"],(25,25,55,55)),(["bad"],(10,10,180,100)),
                             (["label"],(120,80,195,115)),(["bad","label"],(0,0,200,120))):
                with self.assertRaises(ValueError):replace_region(doc,original,keys,box)
                self.assertEqual(xml(doc.root),state)
            doc.lock("bad")
            with self.assertRaises(ValueError):replace_region(doc,original,["bad"],(15,15,65,65))
