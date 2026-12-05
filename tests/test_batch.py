from pathlib import Path
import tempfile
import time
import unittest
from xml.etree import ElementTree

from test_desktop_job import example
from vectorstudio.batch import BatchQueue


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "输出"
        self.output.mkdir()

    def finish(self, queue):
        deadline = time.monotonic() + 45
        while not queue.finished and time.monotonic() < deadline:
            queue.tick()
            time.sleep(0.025)
        self.assertTrue(queue.finished, [e.state for e in queue.entries])

    def test_actual_batch_keeps_collision_and_continues_after_corrupt_input(self):
        png = example(self.root / "重名.png")
        invalid = self.root / "坏图.png"
        invalid.write_bytes(b"not a valid image")
        jpeg = example(self.root / "重名.jpg")
        existing = self.output / "重名.svg"
        existing.write_bytes(b"do not replace")
        before = [p.read_bytes() for p in (png, invalid, jpeg)]
        queue = BatchQueue([png, invalid, jpeg, png], self.output, "style")
        self.addCleanup(queue.cancel)
        self.finish(queue)
        a, b, c = queue.entries
        self.assertEqual([a.state, b.state, c.state], ["done", "failed", "done"])
        self.assertNotEqual(a.target, c.target)
        self.assertEqual({a.target.name, c.target.name}, {"重名-2.svg", "重名-3.svg"})
        self.assertIn("cannot identify image", b.detail)
        self.assertFalse(b.target.exists())
        self.assertEqual(existing.read_bytes(), b"do not replace")
        for result in (a, c):
            self.assertTrue(ElementTree.parse(result.target).getroot().tag.endswith("}svg"))
        self.assertEqual([p.read_bytes() for p in (png, invalid, jpeg)], before)

    def test_cancel_preserves_completed_and_stops_remaining_rows(self):
        sources = [example(self.root / f"sample_{i}.png") for i in range(3)]
        queue = BatchQueue(sources, self.output, "style")
        self.addCleanup(queue.cancel)
        deadline = time.monotonic() + 35
        while queue.entries[0].state != "done" and time.monotonic() < deadline:
            queue.tick()
            time.sleep(0.025)
        self.assertEqual(queue.entries[0].state, "done")
        queue.tick()
        self.assertEqual(queue.entries[1].state, "running")
        queue.cancel()
        self.assertEqual([e.state for e in queue.entries], ["done", "cancelled", "cancelled"])
        self.assertTrue(queue.finished)
        written = list(self.output.glob("*.svg"))
        self.assertEqual(len(written), 1)
        # Windows can spell the same temp directory with an 8.3 alias.
        self.assertTrue(written[0].samefile(queue.entries[0].target))
