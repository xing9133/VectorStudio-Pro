import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from vectorstudio import cell_recovery as r

class RecoveryTests(unittest.TestCase):
    def test_exact_tree_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            with self.assertRaises(ValueError):r.verify_tree(p)
            (p/"app.py").write_text("changed")
            with self.assertRaises(ValueError):r.verify_tree(p)

    def test_wrong_archive_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);a=p/"bad.zip";a.write_bytes(b"wrong")
            with self.assertRaises(ValueError):r.restore(a,p/"new")
            self.assertFalse((p/"new").exists())
