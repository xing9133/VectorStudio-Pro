"""Drive real Tk widgets plus raster/vector pipeline when a display is available."""
import os
import gc
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_desktop_job import example


def exercise_pptx_button(test, root, parent, target, expected_text_boxes=None, force_fake=False):
    from contextlib import ExitStack
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile
    from vectorstudio import pptx_export
    from vectorstudio.pptx_dialog import PPTXDialog
    actual = not force_fake and os.environ.get("VECTORSTUDIO_CELL_CHECKOUT") and os.environ.get("VECTORSTUDIO_CELL_PYTHON")
    parent.pptx_button.invoke()
    dialog=parent.pptx_dialog
    test.assertIsInstance(dialog, PPTXDialog)
    root.update()
    snapshot=dialog.svg.read_bytes()
    test.assertIn(b"svg",snapshot)
    with ExitStack() as stack:
        if not actual:
            dialog.checkout.set(str(target.parent))
            dialog.python.set("stub")
            def write_test_result(src,out,_runtime):
                test.assertEqual(src.read_bytes(),snapshot)
                out.write_bytes(b"simulated desktop-only unit result")
                return {"output":str(out),"native_objects":6,"editable_text_boxes":2}
            stack.enter_context(patch.object(pptx_export,"LocalOOXML",return_value=object()))
            stack.enter_context(patch.object(pptx_export,"export",side_effect=write_test_result))
        with patch("vectorstudio.pptx_dialog.filedialog.asksaveasfilename",return_value=str(target)):
            dialog.export_button.invoke()
            deadline=time.monotonic()+50
            while dialog.future is not None and time.monotonic()<deadline:
                root.update()
                time.sleep(.02)
            test.assertIsNone(dialog.future, dialog.status.get())
            test.assertTrue(target.is_file(), dialog.status.get())
            test.assertEqual(dialog.svg.read_bytes(),snapshot)
            saved=target.read_bytes()
            dialog.export_button.invoke()
            test.assertIn("未覆盖",dialog.status.get())
            test.assertEqual(target.read_bytes(),saved)
        if not actual:
            bad=target.with_stem("requires-shading")
            def reject(*args):
                raise pptx_export.Unsupported("linearGradient cannot be preserved")
            with patch.object(pptx_export,"export",side_effect=reject), patch(
                    "vectorstudio.pptx_dialog.filedialog.asksaveasfilename",return_value=str(bad)):
                dialog.export_button.invoke()
                deadline=time.monotonic()+6
                while dialog.future is not None and time.monotonic()<deadline:
                    root.update()
                    time.sleep(.02)
                test.assertIn("linearGradient",dialog.status.get())
                test.assertFalse(bad.exists())
                test.assertEqual(dialog.svg.read_bytes(),snapshot)
    if actual:
        with ZipFile(target) as z:
            test.assertFalse(any(x.startswith("ppt/media/") for x in z.namelist()))
            slide=ET.fromstring(z.read("ppt/slides/slide1.xml"))
            test.assertTrue(list(slide.iter(pptx_export.P+"sp")))
            if expected_text_boxes is not None:
                test.assertEqual(len(list(slide.iter(pptx_export.A+"t"))),expected_text_boxes)
    dialog.close_button.invoke()


@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST") == "1", "requires a display")
class DesktopGuiTests(unittest.TestCase):
    def setUp(self):
        # Retire Tk roots from previous test methods on the UI thread before
        # starting background workers; Tcl interpreters are thread-affine.
        gc.collect()

    def test_source_changed_after_import_blocks_worker(self):
        import tkinter as tk
        from vectorstudio.desktop import Desktop
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            root=tk.Tk();app=Desktop(root)
            try:
                source=example(Path(temp)/"source.png")
                app.set_source(source);app.diagram_confirmed.set(True)
                app.engine_choice.set("free-svg")
                Image.new("RGB",(180,120),"red").save(source)
                with patch("vectorstudio.desktop.messagebox.showerror"),patch("vectorstudio.desktop.TraceJob") as worker:
                    app.start()
                worker.assert_not_called()
                self.assertFalse(app.diagram_confirmed.get())
                self.assertIsNone(app.job)
                self.assertEqual(str(app.start_button["state"]),"disabled")
            finally:app.close()

    def test_failed_trace_cleans_up_and_preserves_source(self):
        import tkinter as tk
        from unittest.mock import Mock
        from vectorstudio.desktop import Desktop
        with tempfile.TemporaryDirectory() as temp:
            root=tk.Tk()
            app=Desktop(root)
            try:
                source=example(Path(temp)/"source.png")
                app.set_source(source)
                job=Mock();job.poll.side_effect=RuntimeError("test trace failure")
                app.job=job
                app.timer="busy"
                with self.assertRaises(ValueError):app.set_source(source)
                app.timer=None
                with patch("vectorstudio.desktop.messagebox.showerror"):
                    app.poll()
                job.close.assert_called_once()
                self.assertIsNone(app.job)
                self.assertEqual(app.source,source)
                self.assertIsNone(app.images[1])
                self.assertIn("描摹失败",app.status.get())
                self.assertEqual(str(app.save_button["state"]),"disabled")
            finally:app.close()

    def test_multistroke_brush_dialog(self):
        import tkinter as tk
        from types import SimpleNamespace
        from PIL import Image
        from vectorstudio.mask_picker import BrushPicker
        root=tk.Tk();result=[]
        try:
            picker=BrushPicker(root,Image.new("RGBA",(160,100),"white"),(0,0,160,100),result.append)
            root.update()
            picker.start(SimpleNamespace(x=25,y=30));picker.release(SimpleNamespace(x=55,y=30))
            picker.adjust(4)
            picker.start(SimpleNamespace(x=110,y=60));picker.release(SimpleNamespace(x=145,y=60))
            self.assertEqual(len(picker.strokes),2)
            self.assertEqual([s["radius"] for s in picker.strokes],[8,12])
            picker.undo();self.assertEqual(len(picker.strokes),1)
            picker.start(SimpleNamespace(x=100,y=60));picker.release(SimpleNamespace(x=145,y=60))
            picker.accept()
            self.assertEqual(len(result),1);self.assertEqual(len(result[0]),2)
            self.assertEqual([s["radius"] for s in result[0]],[8,12])
        finally:root.destroy()

    def test_import_trace_compare_and_save(self):
        import tkinter as tk
        from vectorstudio.desktop import Desktop

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            input_path = example(folder / "图示.jpg")
            output_path = folder / "输出.svg"
            root = tk.Tk()
            desktop = Desktop(root)
            try:
                root.update()
                with patch("vectorstudio.desktop.filedialog.askopenfilename", return_value=str(input_path)):
                    desktop.open_button.invoke()
                self.assertEqual(desktop.source, input_path)
                self.assertIsNotNone(desktop.photos[0])
                self.assertEqual(str(desktop.start_button["state"]), "disabled")
                desktop.confirm.invoke()
                self.assertEqual(desktop.engine_choice.get(),"cell-precision-64")
                # This test explicitly exercises the always-available fallback.
                desktop.engine_choice.set("free-svg");desktop.engine_changed()
                desktop.start_button.invoke()
                deadline = time.monotonic() + 40
                while desktop.timer is not None and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.02)
                self.assertIsNone(desktop.timer)
                self.assertIsNotNone(desktop.photos[1])
                with patch("vectorstudio.desktop.filedialog.asksaveasfilename", return_value=str(output_path)):
                    desktop.save_button.invoke()
                self.assertTrue(output_path.is_file())
                self.assertGreater(desktop.job.result["audit"]["vector_element_count"], 1)
                exercise_pptx_button(self,root,desktop,folder/"desktop.pptx",force_fake=True)
                self.assertEqual(str(desktop.objects_button["state"]),"normal")
                desktop.objects_button.invoke();root.update()
                ai=desktop.ai_draw_dialog
                ref,svg=ai.semantic_inputs()
                self.assertTrue(ref.is_file());self.assertTrue(svg.is_file())
                self.assertIsNone(ai.future)
                self.assertIsNone(desktop.ocr_dialog)
                self.assertTrue(ai.close());self.assertFalse(ref.exists())
            finally:
                desktop.close()

    def test_batch_widgets_process_two_real_files(self):
        import tkinter as tk
        from vectorstudio.desktop import Desktop

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            output = folder / "outputs"
            output.mkdir()
            first = example(folder / "one.png")
            second = example(folder / "two.jpg")
            root = tk.Tk()
            desktop = Desktop(root)
            try:
                root.update()
                desktop.open_batch()
                batch = desktop.batch_dialog
                with patch("vectorstudio.batch_dialog.filedialog.askopenfilenames",
                           return_value=(str(first), str(second))):
                    batch.add_button.invoke()
                with patch("vectorstudio.batch_dialog.filedialog.askdirectory", return_value=str(output)):
                    batch.folder_button.invoke()
                self.assertEqual(str(batch.run_button["state"]), "disabled")
                batch.confirm.invoke()
                batch.run_button.invoke()
                deadline = time.monotonic() + 40
                while batch.timer is not None and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.02)
                self.assertTrue(batch.queue.finished)
                self.assertEqual([e.state for e in batch.queue.entries], ["done", "done"])
                self.assertEqual({p.name for p in output.glob("*.svg")}, {"one.svg", "two.svg"})
            finally:
                desktop.close()

    def test_ocr_widgets_review_and_save(self):
        import hashlib
        from xml.etree import ElementTree as ET
        import tkinter as tk
        from PIL import Image
        from vectorstudio.desktop import Desktop
        from vectorstudio import ocr

        def wait(root, dialog):
            deadline=time.monotonic()+50
            while dialog.future is not None and time.monotonic()<deadline:
                root.update()
                time.sleep(.025)
            self.assertIsNone(dialog.future, dialog.status.get())

        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            fixture=os.environ.get("VECTORSTUDIO_OCR_GUI_FIXTURE")
            source=Path(fixture) if fixture else example(folder/"source.png")
            output=folder/"out.svg"
            before=hashlib.sha256(source.read_bytes()).hexdigest()
            approved="入院评估" if fixture else "Corrected NF-κB"
            root=tk.Tk()
            desktop=Desktop(root)
            try:
                def fake_detect(src,path,_runtime):
                    ocr._write_json(path,{"review_schema":ocr.SCHEMA,**ocr._identity(src),
                        "text_elements":[{"id":"ocr-001","content":"Auto","approved":False,
                                           "ocr_polygon":[[5,5],[40,5],[40,25],[5,25]]},
                                          {"id":"ocr-002","content":"Other","approved":False,
                                           "ocr_polygon":[[5,35],[40,35],[40,55],[5,55]]}]})
                def fake_apply(src,path,dest,_runtime,_quality,**options):
                    self.assertTrue(options.get("fit_typography"))
                    self.assertTrue(options.get("protect_outside"))
                    confirmed=ocr._approved(ocr._json(path),ocr._identity(src))
                    with Image.open(src) as im:
                        width,height=im.size
                    svg=ET.Element(ocr.SVG+"svg",{"width":str(width),"height":str(height)})
                    for r in confirmed:
                        ET.SubElement(svg,ocr.SVG+"text",{"x":"5","y":"20","id":r["id"]}).text=r["content"]
                    ET.ElementTree(svg).write(dest,encoding="utf-8")
                    return {"restored_labels":len(confirmed)}

                with patch("vectorstudio.desktop.filedialog.askopenfilename",return_value=str(source)):
                    desktop.open_button.invoke()
                desktop.open_ocr();self.assertIsNone(desktop.ocr_dialog)
                desktop.confirm.invoke()
                self.assertTrue(desktop.diagram_confirmed.get())
                desktop.open_ocr()
                dialog=desktop.ocr_dialog
                self.assertIsNotNone(dialog)
                root.update()
                if not fixture:
                    dialog.checkout.set(str(folder))
                    dialog.home.set(str(folder))
                from contextlib import ExitStack
                with ExitStack() as stack:
                    if not fixture:  # CI tests Tk controls; optional Linux run exercises real engine.
                        stack.enter_context(patch.object(ocr,"LocalRuntime",return_value=object()))
                        stack.enter_context(patch.object(ocr,"detect",side_effect=fake_detect))
                        stack.enter_context(patch.object(ocr,"apply",side_effect=fake_apply))
                    dialog.detect_button.invoke()
                    wait(root,dialog)
                    rows=dialog.review["text_elements"]
                    self.assertGreaterEqual(len(rows),2)
                    self.assertTrue(all(not r["approved"] for r in rows))
                    self.assertEqual(str(dialog.preview_button["state"]),"disabled")
                    if fixture:
                        key=str(next(i for i,r in enumerate(rows) if r["content"]==approved))
                        dialog.tree.selection_set(key)
                        dialog.selection()
                    dialog.edit.set(approved)
                    dialog.tick.invoke()
                    dialog.update_button.invoke()
                    dialog.preview_button.invoke()
                    wait(root,dialog)
                    self.assertIsNotNone(dialog.preview_image,dialog.status.get())
                    self.assertFalse(output.exists())
                    with patch("vectorstudio.ocr_dialog.filedialog.asksaveasfilename",
                               return_value=str(output)), patch("vectorstudio.ocr_dialog.messagebox.askyesno",return_value=True):
                        dialog.save_button.invoke()
                        self.assertTrue(output.is_file(),dialog.status.get())
                        saved=output.read_bytes()
                        dialog.save_button.invoke()
                        self.assertEqual(output.read_bytes(),saved)
                    svg=ET.parse(output)
                    self.assertEqual([e.text for e in svg.iter(ocr.SVG+"text")],[approved])
                    self.assertFalse(list(svg.iter(ocr.SVG+"image")))
                    self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),before)
                    if fixture:
                        # Accept remaining real candidates so they do not remain as
                        # outlined glyphs with potentially unsupported stroke styles.
                        for row_key in dialog.tree.get_children():
                            dialog.tree.selection_set(row_key)
                            dialog.selection()
                            dialog.approved.set(True)
                            dialog.update_button.invoke()
                        dialog.preview_button.invoke()
                        wait(root,dialog)
                        self.assertIsNotNone(dialog.result,dialog.status.get())
                    exercise_pptx_button(self,root,dialog,folder/"reviewed.pptx",
                                         expected_text_boxes=len(rows) if fixture else None)
                    # A later edit invalidates the previous preview.
                    dialog.edit.set("changed again")
                    dialog.update_button.invoke()
                    self.assertEqual(str(dialog.save_button["state"]),"disabled")
            finally:
                desktop.close()

    @unittest.skipUnless(os.environ.get("VECTORSTUDIO_CELL_CHECKOUT") and
                         os.environ.get("VECTORSTUDIO_CELL_PYTHON"),
                         "requires independent prepared cell_su7")
    def test_original_preview_with_real_native_pptx_backend(self):
        from PIL import Image, ImageDraw
        import tkinter as tk
        from vectorstudio.desktop import Desktop
        with tempfile.TemporaryDirectory() as path:
            folder=Path(path)
            source=folder/"simple.png"
            image=Image.new("RGB",(400,240),"white")
            draw=ImageDraw.Draw(image)
            draw.rectangle((30,50,160,173),fill="#b4daf1")
            draw.rectangle((241,65,346,167),fill="#389977")
            image.save(source)
            digest=source.read_bytes()
            root=tk.Tk()
            app=Desktop(root)
            try:
                app.set_source(source)
                app.confirm.invoke()
                app.start_button.invoke()
                deadline=time.monotonic()+25
                while app.timer is not None and time.monotonic()<deadline:
                    root.update()
                    time.sleep(.02)
                self.assertIsNotNone(app.images[1],app.status.get())
                exercise_pptx_button(self,root,app,folder/"real.pptx",expected_text_boxes=0)
                self.assertEqual(source.read_bytes(),digest)
            finally:
                app.close()
