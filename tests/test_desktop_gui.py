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
