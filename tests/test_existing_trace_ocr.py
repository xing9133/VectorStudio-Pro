"""Local text recovery tests use explicit reviewed OCR rows, not live OCR inference."""
import tempfile,json,unittest
from pathlib import Path
from vectorstudio import ocr
from vectorstudio.existing_trace_ocr import restore
from vectorstudio.svg_document import SVGDocument,xml,tag

SVG="""<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200" viewBox="0 0 320 200"><rect id="bg" width="320" height="200" x="0" y="0" fill="#ffffff"/><path id="old-letter" d="M 44 42 L 67 42 L 67 57 L 44 57 Z" fill="#202020"/><path id="old-letter2" d="M 84 42 L 111 42 L 111 57 L 84 57 Z" fill="#202020"/><rect id="cell" x="180" y="100" width="80" height="60" fill="#33aa99"/></svg>"""
class ExistingTraceOCRTests(unittest.TestCase):
    def test_local_text_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);svg=p/"original.svg";svg.write_text(SVG)
            doc=SVGDocument(svg);source=p/"source.png";doc.preview().save(source)
            review=p/"review.json"
            rows=[{"id":"ocr-001","content":"Signal A","approved":True,"ocr_polygon":[[40,38],[120,38],[120,66],[40,66]],"ocr_confidence":.96,
                   "vs_text_style":{"font_family":"Arial","font_size":12,"fill":"#203040"}},
                  {"id":"ocr-002","content":"ignored","approved":False,"ocr_polygon":[[180,100],[250,100],[250,160],[180,160]]}]
            review.write_text(json.dumps({"review_schema":ocr.SCHEMA,**ocr._identity(source),"text_elements":rows}))
            old=svg.read_bytes();out=p/"editable.svg"
            r=restore(source,review,svg,out)
            self.assertTrue(r["preserved_existing_trace"])
            self.assertEqual(r["restored_labels"],1)
            self.assertLessEqual(r["local_label_report"]["outside_changed_pixels"],32)
            result=SVGDocument(out);node=result.nodes["ocr-001"]
            self.assertEqual(tag(node),"text");self.assertEqual(node.text,"Signal A")
            self.assertEqual(node.get("font-family"),"Arial");self.assertEqual(node.get("fill"),"#203040")
            self.assertEqual(node.get("data-vs-ocr-confidence"),"96.0000")
            self.assertEqual(xml(result.nodes["cell"]),xml(doc.nodes["cell"]))
            self.assertEqual(svg.read_bytes(),old)
            state=xml(result.root);result.style("ocr-001",text="Signal B")
            self.assertEqual(result.nodes["ocr-001"].text,"Signal B")
            self.assertTrue(result.undo());self.assertEqual(xml(result.root),state)
            with self.assertRaises(FileExistsError):restore(source,review,svg,out)
    def test_complex_background_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);svg=p/"original.svg";svg.write_text(SVG)
            source=p/"source.png";SVGDocument(svg).preview().save(source)
            review=p/"review.json"
            row={"id":"ocr-001","content":"label","approved":True,"ocr_polygon":[[170,90],[210,90],[210,130],[170,130]]}
            review.write_text(json.dumps({"review_schema":ocr.SCHEMA,**ocr._identity(source),"text_elements":[row]}))
            out=p/"bad.svg"
            with self.assertRaises(ValueError):restore(source,review,svg,out)
            self.assertFalse(out.exists())
if __name__=="__main__":unittest.main()
