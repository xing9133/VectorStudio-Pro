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
