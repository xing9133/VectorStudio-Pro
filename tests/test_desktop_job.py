import hashlib
from pathlib import Path
import tempfile
import time
import unittest
from xml.etree import ElementTree

from PIL import Image, ImageDraw

from vectorstudio.desktop_job import TraceJob


def example(path):
    image = Image.new("RGB", (180, 120), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((22, 24, 81, 90), fill="#4280b8")
    draw.ellipse((102, 21, 151, 91), fill="#e69141")
    image.save(path)
    return path


class DesktopJobTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_preview_and_export_real_png_and_jpeg(self):
        for extension in ("png", "jpg"):
            with self.subTest(extension=extension):
                source = example(self.folder / f"图示.{extension}")
                checksum = hashlib.sha256(source.read_bytes()).hexdigest()
                job = TraceJob(source, "style")
                try:
                    deadline = time.monotonic() + 35
                    while not (report := job.poll()) and time.monotonic() < deadline:
                        time.sleep(0.03)
                    self.assertIsNotNone(report)
                    self.assertEqual(job.preview().size, (180, 120))
                    self.assertGreater(report["audit"]["vector_element_count"], 1)
                    target = source.with_suffix(".svg")
                    if target.exists():
                        target = self.folder / "JPEG.svg"
                    self.assertEqual(job.export(target), target)
                    self.assertTrue(ElementTree.parse(target).getroot().tag.endswith("}svg"))
                    payload = target.read_bytes()
                    self.assertEqual(hashlib.sha256(payload).hexdigest(), report["audit"]["sha256"])
                    with self.assertRaises(FileExistsError):
                        job.export(target)
                    self.assertEqual(target.read_bytes(), payload)
                    self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), checksum)
                finally:
                    job.close()

    def test_repeated_worker_lifecycle_releases_private_folders(self):
        for index in range(4):
            source=example(self.folder/f"连续-{index}.png")
            checksum=hashlib.sha256(source.read_bytes()).hexdigest()
            job=TraceJob(source,"style")
            private=Path(job._temp.name)
            self.addCleanup(job.close)
            if index%2==0:
                deadline=time.monotonic()+35
                while job.poll() is None and time.monotonic()<deadline:
                    time.sleep(.03)
                self.assertIsNotNone(job.poll())
                output=self.folder/f"连续-{index}.svg"
                job.export(output)
                self.assertTrue(output.is_file())
            job.close()
            job.close()
            self.assertFalse(private.exists())
            self.assertIsNotNone(job._process.poll())
            self.assertIsNone(job.poll())
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),checksum)

    def test_cleanup_failure_invalidates_result_and_can_retry(self):
        from unittest.mock import patch
        source=example(self.folder/"cleanup.png")
        job=TraceJob(source,"style")
        self.addCleanup(job.close)
        private=Path(job._temp.name)
        deadline=time.monotonic()+35
        while job.poll() is None and time.monotonic()<deadline:
            time.sleep(.03)
        self.assertIsNotNone(job.poll())
        with patch.object(job._temp,"cleanup",side_effect=PermissionError("locked temp")):
            with self.assertRaises(PermissionError):job.close()
        self.assertFalse(job._closed)
        self.assertIsNone(job.poll())
        with self.assertRaises(RuntimeError):job.export(self.folder/"must-not-export.svg")
        job.close()
        self.assertFalse(private.exists())

    def test_cancelled_job_cannot_export_and_cleans_up(self):
        source = example(self.folder / "start.png")
        job = TraceJob(source, "style")
        self.addCleanup(job.close)
        job.close()
        target = self.folder / "unused.svg"
        with self.assertRaises(RuntimeError):
            job.export(target)
        self.assertFalse(target.exists())
        self.assertTrue(source.is_file())
