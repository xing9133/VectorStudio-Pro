import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.asset_starter import ITEMS,svg

FIXTURE='<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160" viewBox="0 0 240 160"><rect id="bg" width="240" height="160" fill="#ffffff"/><ellipse id="old" cx="70" cy="60" rx="35" ry="20" fill="#bbbbbb"/><path id="arrow" d="M110 60 L160 60" stroke="#222" stroke-width="3"/></svg>'
class ReplacementTests(unittest.TestCase):
    def test_preview_commit_undo_and_locked_rejection(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"a.svg";p.write_text(FIXTURE);d=SVGDocument(p)
            initial=xml(d.root);before=d.preview().tobytes()
            data=svg(ITEMS[0][3])
            proposal=d.preview_asset_replacement("old",data)
            self.assertEqual(xml(d.root),initial)
            self.assertNotEqual(proposal["after"].tobytes(),before)
            key=d.apply_asset_replacement(proposal)
            self.assertEqual(d.nodes["old"].get("display"),"none")
            self.assertEqual(d.preview().tobytes(),proposal["after"].tobytes())
            self.assertIn(key,d.nodes)
            d.undo();self.assertEqual(d.preview().tobytes(),before)
            d.lock("old")
            with self.assertRaises(ValueError):d.preview_asset_replacement("old",data)
            d.undo()
            with self.assertRaises(ValueError):d.preview_asset_replacement("bg",data)
            p2=Path(tmp)/"out.svg";d.export(p2)
    def test_stale_plan_rejected(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"a.svg";p.write_text(FIXTURE);d=SVGDocument(p)
            proposal=d.preview_asset_replacement("old",svg(ITEMS[0][3]))
            d.move_many(["old"],5,0)
            with self.assertRaises(ValueError):d.apply_asset_replacement(proposal)
