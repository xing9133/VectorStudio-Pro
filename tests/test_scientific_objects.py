from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from vectorstudio.svg_document import SVGDocument, xml
from vectorstudio.scientific_objects import confirm, pick_units, export_selection

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="outer" x="10" y="10" width="40" height="40" fill="#aa8844"/><rect id="keep" x="75" y="10" width="20" height="20" fill="#008855"/><circle id="inner" cx="30" cy="30" r="10" fill="#eeeecc"/></svg>'

class ScientificObjectsTests(unittest.TestCase):
    def test_reviewed_object_pick_promote_export_and_edit(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            doc=SVGDocument(p);before=doc.preview().tobytes()
            doc.name_object_set(["outer","inner"],"Mitochondrion 1")
            self.assertEqual(pick_units(doc,["inner","outer"]),[("outer","inner")])
            self.assertEqual(pick_units(doc,["inner"],deep=True),[("inner",)])
            key=confirm(doc,["outer","inner"],"Mitochondrion 1")
            self.assertEqual(doc.preview().tobytes(),before)
            self.assertEqual(doc.nodes[key].get("data-name"),"Mitochondrion 1")
            self.assertEqual(len(doc.nodes[key]),2)
            output=Path(tmp)/"mitochondrion.svg"
            export_selection(doc,[key],output)
            reopened=SVGDocument(output)
            self.assertEqual(reopened.preview().size,(42,42))
            self.assertNotIn("keep",reopened.nodes)
            self.assertEqual(doc.preview().tobytes(),before)
            duplicate=doc.duplicate_objects([key],60,20)
            self.assertEqual(len(duplicate),1)
            doc.delete_objects(duplicate)
            self.assertEqual(doc.preview().tobytes(),before)
            doc.move_many([key],0,20)
            self.assertEqual(doc.preview().getpixel((30,50))[:3],(238,238,204))
            doc.undo()
            self.assertEqual(doc.preview().tobytes(),before)

    def test_partial_set_rejected(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            doc=SVGDocument(p)
            doc.name_object_set(["outer","inner"],"Mitochondrion")
            before=xml(doc.root)
            with self.assertRaises(ValueError):
                confirm(doc,["outer"],"Incomplete")
            self.assertEqual(xml(doc.root),before)


class ContourExtractionTests(unittest.TestCase):
    def test_current_editor_contour_review_with_graphics_wrapper(self):
        from vectorstudio.scientific_objects import propose_contour, apply_contour
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><g id="vs-graphics-layer" data-name="Graphics"><path id="mixed" d="M 10 10 L 50 10 L 50 50 L 10 50 Z M 90 10 L 120 10 L 120 40 L 90 40 Z" fill="#aa8844"/><circle id="inner" cx="30" cy="30" r="10" fill="#eeeecc"/></g></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(svg)
            d=SVGDocument(p);before=xml(d.root)
            proposal=propose_contour(d,[(5,5),(55,5),(55,55),(5,55)],"Mitochondrion")
            self.assertEqual(xml(d.root),before)
            self.assertEqual(proposal["report"]["status"],"partial_group")
            self.assertEqual(proposal["isolated"].getpixel((100,20))[3],0)
            self.assertEqual(proposal["removed"].getpixel((100,20)),d.preview().getpixel((100,20)))
            self.assertEqual(proposal["removed"].getpixel((30,30))[3],0)
            with self.assertRaises(ValueError):apply_contour(d,proposal)
            key=apply_contour(d,proposal,confirmed=True)
            self.assertEqual(d.nodes[key].get("data-vs-scientific-object"),"candidate")
            self.assertEqual(d.preview().tobytes(),proposal["before"].tobytes())
            d.undo();self.assertEqual(xml(d.root),before)
            d.move_many(["inner"],1,0)
            with self.assertRaises(ValueError):apply_contour(d,proposal,confirmed=True)
