"""Assert no Python socket use in a real CLI trace."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw


class OfflineTrace(unittest.TestCase):
    def test_trace_with_python_sockets_blocked(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = Image.new("RGB", (128, 96), "white")
            ImageDraw.Draw(image).rectangle((12, 15, 103, 82), fill="#123c88")
            image.save(root / "source.png")
            # sys.audit catches Python socket events. This is not an OS-level
            # claim about arbitrary C extensions.
            launcher = """
import sys
def guard(event, _):
    if event.startswith("socket."):
        raise RuntimeError(f"network event blocked: {event}")
sys.addaudithook(guard)
from vectorstudio.cli import main
raise SystemExit(main())
"""
            proc = subprocess.run(
                [sys.executable, "-c", launcher, "trace", "source.png",
                 "converted.svg", "--input-kind", "diagram"], cwd=root,
                env=dict(os.environ, PYTHONUTF8="1"), capture_output=True,
                encoding="utf-8", timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((root / "converted.svg").is_file())
