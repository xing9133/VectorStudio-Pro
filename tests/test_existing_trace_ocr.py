"""Local text recovery tests use explicit reviewed OCR rows, not live OCR inference."""
import tempfile,json,unittest,os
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
@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class ManualBoxGUI(unittest.TestCase):
    def test_mouse_box_to_native_text_without_ocr(self):
        import tkinter as tk
        from unittest.mock import patch
        from vectorstudio.ocr_dialog import OCRDialog
        from vectorstudio.canvas_pick import hits
        root=tk.Tk()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp);base=p/"trace.svg";base.write_text(SVG)
                doc=SVGDocument(base);original=doc.preview();src=p/"source.png";original.save(src)
                o=OCRDialog(root,src,original,"style",base_svg=base.read_bytes())
                root.update();o.manual_button.invoke();root.update()
                self.assertTrue(o.manual_box_mode)
                x,y,sx,sy=o.source_hit_mapping
                def point(a,b):return dict(x=round(x+a*sx),y=round(y+b*sy))
                with patch("vectorstudio.ocr_dialog.simpledialog.askstring",return_value="Signal A") as dialog:
                    o.canvas.event_generate("<ButtonPress-1>",**point(39,37))
                    o.canvas.event_generate("<B1-Motion>",**point(121,67))
                    o.canvas.event_generate("<ButtonRelease-1>",**point(121,67))
                    root.update()
                    self.assertEqual(dialog.call_count,1)
                self.assertIsNotNone(o.review);self.assertEqual(len(o.review["text_elements"]),1)
                self.assertFalse(o.manual_box_mode)
                row=o.review["text_elements"][0];self.assertTrue(row["manual"])
                self.assertFalse(row["approved"])
                self.assertEqual(row["content"],"Signal A")
                o.approved.set(True);self.assertTrue(o.update_row())
                row["vs_text_style"]={"font_size":12,"font_family":"Arial","fill":"#203040"}
                # Test actual local restoration worker without OCR runtime.
                with patch("vectorstudio.ocr_dialog.messagebox.askyesno",return_value=True):
                    o.preview_existing()
                self.assertIsNotNone(o.future)
                o.future.result(timeout=30)
                # Let the ordinary poll callback deliver the rendered result.
                import time
                deadline=time.monotonic()+5
                while o.future is not None and time.monotonic()<deadline:
                    root.update();time.sleep(.01)
                self.assertIsNotNone(o.result,msg=o.status.get())
                d=SVGDocument(o.result);key=row["id"]
                self.assertEqual(tag(d.nodes[key]),"text")
                self.assertEqual(d.nodes[key].text,"Signal A")
                self.assertEqual(xml(d.nodes["cell"]),xml(doc.nodes["cell"]))
                self.assertEqual(base.read_text(),SVG)
                self.assertTrue(o.close())
        finally:root.destroy()

if __name__=="__main__":unittest.main()
