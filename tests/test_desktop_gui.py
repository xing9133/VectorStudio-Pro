"""Drive real Tk widgets plus raster/vector pipeline when a display is available."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_desktop_job import example


@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST") == "1", "requires a display")
class DesktopGuiTests(unittest.TestCase):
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
                desktop.batch_button.invoke()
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
                def fake_apply(src,path,dest,_runtime,_quality):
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
                self.assertEqual(str(desktop.ocr_button["state"]),"disabled")
                desktop.confirm.invoke()
                self.assertEqual(str(desktop.ocr_button["state"]),"normal")
                desktop.ocr_button.invoke()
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
                               return_value=str(output)):
                        dialog.save_button.invoke()
                        self.assertTrue(output.is_file(),dialog.status.get())
                        saved=output.read_bytes()
                        dialog.save_button.invoke()
                        self.assertEqual(output.read_bytes(),saved)
                    svg=ET.parse(output)
                    self.assertEqual([e.text for e in svg.iter(ocr.SVG+"text")],[approved])
                    self.assertFalse(list(svg.iter(ocr.SVG+"image")))
                    self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),before)
                    # A later edit invalidates the previous preview.
                    dialog.edit.set("changed again")
                    dialog.update_button.invoke()
                    self.assertEqual(str(dialog.save_button["state"]),"disabled")
            finally:
                desktop.close()
