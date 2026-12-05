from pathlib import Path
import tempfile
import unittest
from vectorstudio.illustrator_native import make_script,parse_report,export

class IllustratorContractTests(unittest.TestCase):
    def test_script_isolated_open_save_close_and_reopen(self):
        s=make_script(Path("x'scientific.svg"),Path("out.ai"))
        self.assertIn("app.open(source)",s)
        self.assertIn("doc.saveAs(target,opts)",s)
        self.assertIn("app.open(target)",s)
        self.assertIn("doc.rasterItems.length",s)
        self.assertNotIn("app.activeDocument",s)
        self.assertNotIn("app.quit",s)
        self.assertNotIn("documents[",s)

    def test_exact_live_text_validation(self):
        label="NF-κB → Ca²⁺"
        encoded=label.encode("utf-16-be").hex()
        r=parse_report("VS-AI|30.0|10|2|1|"+encoded,[label])
        self.assertEqual(r["editable_text_frames"],1)
        self.assertEqual(r["compound_paths"],2)
        for s in ("VS-AI|30.0|10|2|1|","VS-AI|30.0|0|0|0|","fake"):
            with self.assertRaises(ValueError):parse_report(s,[label])
        with self.assertRaises(ValueError):parse_report("VS-AI|30.0|10|2|1|"+encoded,["Other"])
