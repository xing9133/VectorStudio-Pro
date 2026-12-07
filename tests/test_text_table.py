import os,tempfile,unittest
from pathlib import Path
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.text_table import native_rows,replace_text,set_hidden,validate_format,apply_ocr_formats,ocr_values
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="360" height="200" viewBox="0 0 360 200"><g id="graphics"><rect id="cell" x="5" y="70" width="120" height="110" fill="#88aacc"/></g><g id="labels" font-family="Arial" font-size="18" fill="#123456"><text id="ocr-001" x="12" y="35">NF-KB</text><text id="ocr-002" x="145" y="35" style="fill:#555555">NF-KB</text></g></svg>'
class TextTableTests(unittest.TestCase):
    def test_literal_batch_and_undo_geometry_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"input.svg";p.write_bytes(SVG);doc=SVGDocument(p)
            geometry=xml(doc.nodes["graphics"]);orig=xml(doc.root)
            rows=native_rows(doc)
            self.assertEqual(len(rows),2);self.assertEqual(rows[0]["font"],"Arial")
            self.assertEqual(rows[0]["fill"],"#123456");self.assertEqual(rows[1]["fill"],"#555555")
            self.assertIsNone(rows[0]["confidence"])
            self.assertEqual(replace_text(doc,["ocr-001","ocr-002"],"NF-KB","NF-κB"),2)
            self.assertEqual([r["text"] for r in native_rows(doc)],["NF-κB","NF-κB"])
            self.assertEqual(xml(doc.nodes["graphics"]),geometry)
            self.assertTrue(doc.undo());self.assertEqual(orig,xml(doc.root));self.assertTrue(doc.redo())
            doc.style_many(["ocr-001","ocr-002"],font_size=21,font_family="Arial",fill="#aabbcc")
            self.assertEqual({r["fill"] for r in native_rows(doc)},{"#aabbcc"})
            previous=xml(doc.root);set_hidden(doc,["ocr-001","ocr-002"],True)
            self.assertTrue(all(r["hidden"] for r in native_rows(doc)));self.assertEqual(xml(doc.nodes["graphics"]),geometry)
            self.assertTrue(doc.undo());self.assertEqual(xml(doc.root),previous)
            doc.lock("ocr-002")
            previous=xml(doc.root)
            with self.assertRaises(ValueError):replace_text(doc,["ocr-001","ocr-002"],"NF-κB","FADD")
            self.assertEqual(xml(doc.root),previous);self.assertEqual(p.read_bytes(),SVG)
    def test_reviewed_format_and_confidence_after_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"restored.svg";p.write_bytes(SVG);doc=SVGDocument(p);geometry=xml(doc.nodes["graphics"])
            rows=[{"id":"ocr-001","content":"NF-KB","approved":True,"ocr_confidence":.91,"ocr_polygon":[[1,1],[30,1],[30,14],[1,14]],"vs_text_style":{"font_size":24,"font_family":"Arial","fill":"#334455","font_weight":"bold"}},
                  {"id":"ocr-002","content":"NF-KB","approved":True,"manual":True,"ocr_confidence":0.0}]
            self.assertEqual(ocr_values(rows[0])[-1],"91.0%")
            self.assertEqual(ocr_values(rows[1])[-1],"—")
            apply_ocr_formats(p,rows);restored=SVGDocument(p);r=native_rows(restored)
            self.assertEqual(r[0]["size"],"24");self.assertEqual(r[0]["fill"],"#334455");self.assertEqual(r[0]["confidence"],91)
            self.assertIsNone(r[1]["confidence"]);self.assertEqual(xml(restored.nodes["graphics"]),geometry)
            self.assertEqual([x["text"] for x in r],["NF-KB","NF-KB"])
            with self.assertRaises(ValueError):validate_format({"font_size":float("nan")})
            with self.assertRaises(ValueError):validate_format({"fill":"url(https://bad.example)"})
            with self.assertRaises(ValueError):validate_format({"text":"not a format"})
@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class TextTableGUI(unittest.TestCase):
    def test_actual_editor_tab_and_selection(self):
        import tkinter as tk
        from vectorstudio.editor_dialog import EditorDialog
        root=tk.Tk()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/"input.svg";p.write_bytes(SVG);doc=SVGDocument(p)
                d=EditorDialog(root,doc.preview(),None,"fixture",document=doc)
                root.update();d.right_tabs.select(d.text_table.frame);root.update()
                table=d.text_table.table
                self.assertEqual(len(table.get_children()),2)
                table.selection_set("ocr-001");d.text_table.select();root.update()
                self.assertEqual(d.selected,"ocr-001");self.assertEqual(d.tree.selection(),("ocr-001",))
                d.tree.selection_set("ocr-002");d.select();root.update()
                self.assertEqual(table.selection(),("ocr-002",))
                d.execute(lambda:d.doc.style("ocr-002",text="FADD",font_size=20,fill="#334455"))
                self.assertEqual(table.set("ocr-002","text"),"FADD")
                d.undo();self.assertEqual(table.set("ocr-002","text"),"NF-KB")
                d.text_table.query.set("not found");root.update();self.assertFalse(table.get_children())
                d.text_table.query.set("");root.update();self.assertEqual(len(table.get_children()),2)
                d.window.destroy()
        finally:root.destroy()
if __name__=="__main__":unittest.main()


class RecoveryAuditTests(unittest.TestCase):
    def test_native_recovery_denominator_and_missing(self):
        from vectorstudio.text_table import recovery_audit
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"input.svg";p.write_bytes(SVG);d=SVGDocument(p)
            rows=[{"id":"ocr-001","content":"NF-KB","approved":True},
                  {"id":"ocr-002","content":"NF-κB","approved":True},
                  {"id":"missing","content":"ATP","approved":True},
                  {"id":"unapproved","content":"HIF-1α","approved":False}]
            report=recovery_audit(d,rows)
            self.assertEqual(report["editable_exact_rows"],1)
            self.assertEqual(report["approved_not_recovered"],2)
            self.assertEqual(report["not_approved_rows"],1)
            self.assertAlmostEqual(report["approved_recovery_fraction"],1/3)
            self.assertFalse(report["source_label_total_known"])
            self.assertEqual([r["status"] for r in report["rows"]],["editable_exact","content_mismatch","missing_native_text","not_approved"])
            d.lock("ocr-001")
            self.assertEqual(recovery_audit(d,rows)["rows"][0]["status"],"not_visible_editable")
