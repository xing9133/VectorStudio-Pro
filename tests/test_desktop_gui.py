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

    @unittest.skipUnless(os.environ.get("VECTORSTUDIO_OCR_TEST") == "1", "requires local OCR data")
    def test_ocr_review_uses_real_engine_and_writes_edited_native_text(self):
        import tkinter as tk
        from xml.etree import ElementTree as ET

        from vectorstudio.desktop import Desktop
        from test_labels import bilingual_fixture, fingerprint

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source, target = folder / "图示.png", folder / "文字.svg"
            bilingual_fixture(source)
            original = fingerprint(source)
            root = tk.Tk()
            desktop = Desktop(root)
            try:
                desktop.set_source(source)
                self.assertEqual(str(desktop.ocr_button["state"]), "disabled")
                desktop.confirm.invoke()
                desktop.ocr_button.invoke()
                review = desktop.ocr_dialog
                data = os.environ.get("VECTORSTUDIO_TEST_TESSDATA")
                with patch.dict(os.environ, {"TESSDATA_PREFIX": data} if data else {}):
                    review.scan_button.invoke()
                    deadline = time.monotonic() + 45
                    while review.timer is not None and time.monotonic() < deadline:
                        root.update()
                        time.sleep(0.02)
                self.assertIsNone(review.timer)
                rows = review.table.get_children()
                self.assertGreaterEqual(len(rows), 3, review.status.get())
                labels = " ".join(review.table.set(row, "text") for row in rows)
                self.assertIn("离线测试", "".join(labels.split()), labels)
                self.assertIn("pipeline", labels.lower())
                self.assertEqual(str(review.save_button["state"]), "disabled")
                review.table.selection_set(rows[0])
                root.update()
                self.assertTrue(review.preview.find_withtag("label-box"))
                review.text.set("校正 <Editable> & Text")
                self.assertEqual(str(review.confirm["state"]), "disabled")
                review.apply_button.invoke()
                self.assertEqual(review.table.set(rows[0], "text"), "校正 <Editable> & Text")
                review.table.selection_set(rows[-1])
                root.update()
                review.drop_button.invoke()
                review.confirm.invoke()
                self.assertEqual(str(review.save_button["state"]), "normal")
                with patch("vectorstudio.ocr_dialog.filedialog.asksaveasfilename", return_value=str(target)):
                    review.save_button.invoke()
                tree = ET.parse(target)
                nodes = tree.findall(".//{http://www.w3.org/2000/svg}text")
                self.assertEqual(len(nodes), len(rows) - 1)
                self.assertEqual(nodes[0].text, "校正 <Editable> & Text")
                self.assertEqual(fingerprint(source), original)
                self.assertFalse(tree.findall(".//{http://www.w3.org/2000/svg}image"))
                saved = fingerprint(target)
                with patch("vectorstudio.ocr_dialog.filedialog.asksaveasfilename", return_value=str(target)):
                    review.save()
                self.assertEqual(fingerprint(target), saved)
                self.assertIn("未导出", review.status.get())
            finally:
                desktop.close()

    @unittest.skipUnless(os.environ.get("VECTORSTUDIO_OCR_TEST") == "1", "requires local OCR data")
    def test_ocr_review_drag_selects_one_source_region(self):
        import tkinter as tk
        from vectorstudio.desktop import Desktop
        from test_labels import bilingual_fixture

        with tempfile.TemporaryDirectory() as temp:
            img = Path(temp) / "图示.png"
            bilingual_fixture(img)
            root = tk.Tk()
            desktop = Desktop(root)
            try:
                desktop.set_source(img)
                desktop.confirm.invoke()
                desktop.ocr_button.invoke()
                review = desktop.ocr_dialog
                root.update()
                review.region_toggle.invoke()
                review.scan_button.invoke()
                self.assertIsNone(review.future)  # no whole-image fallback in region mode
                left, top, sx, sy = review.transform
                ax, ay, bx, by = (round(left + sx * 22), round(top + sy * 20),
                                  round(left + sx * 421), round(top + sy * 120))
                review.preview.event_generate("<ButtonPress-1>", x=ax, y=ay)
                review.preview.event_generate("<B1-Motion>", x=bx, y=by)
                review.preview.event_generate("<ButtonRelease-1>", x=bx, y=by)
                root.update()
                self.assertEqual(len(review.regions), 1)
                self.assertTrue(review.preview.find_withtag("roi-box"))
                for got, expected in zip(review.regions[0], (22, 20, 399, 100)):
                    self.assertAlmostEqual(got, expected, delta=3)
                data = os.environ.get("VECTORSTUDIO_TEST_TESSDATA")
                with patch.dict(os.environ, {"TESSDATA_PREFIX": data} if data else {}):
                    review.scan_button.invoke()
                    until = time.monotonic() + 40
                    while review.timer is not None and time.monotonic() < until:
                        root.update()
                        time.sleep(0.02)
                self.assertIsNone(review.timer)
                self.assertIsNotNone(review.draft, review.status.get())
                text = "".join(text["text"] for text in review.draft["labels"])
                self.assertIn("离线测试", text)
                self.assertNotIn("pipeline", text.lower())
                self.assertFalse(review.draft["reviewed"])
                self.assertEqual(str(review.save_button["state"]), "disabled")
            finally:
                desktop.close()
