"""Codex bridge contract tests; no real account/model calls."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from types import SimpleNamespace

from PIL import Image
from vectorstudio import codex_skill as cs
from vectorstudio.desktop_job import TraceJob


class CodexContractTests(unittest.TestCase):
    def test_requires_per_image_authorization(self):
        with self.assertRaises(ValueError):
            cs.reconstruct("not-read.png","out.svg",binary=None,checkout=None,home=None,python=None)
        with self.assertRaises(ValueError):
            TraceJob(Path("not-read.png"),"style",engine=cs.ENGINE,codex_options=("a","b","c","d"))

    def test_flags_and_no_approval_bypass(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"result.svg").write_text("fixture")
            with patch("vectorstudio.codex_skill.subprocess.run",return_value=SimpleNamespace(returncode=0)) as call:
                cs.run_codex(p/"codex",p,p,p/"python")
                args=call.call_args.args[0]
                self.assertIn("workspace-write",args)
                self.assertIn("--ignore-user-config",args)
                self.assertIn("--ephemeral",args)
                self.assertIn("sandbox_workspace_write.network_access=false",args)
                self.assertIn("approval_policy=\"never\"",args)
                self.assertIn("$free-svg",args[-1])
                self.assertNotIn("--yolo",args)
                self.assertEqual(call.call_args.kwargs["env"]["FREE_SVG_NO_SETUP"],"1")

    def test_validated_candidate_rejects_raster_and_wrong_canvas(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"result.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80"><rect width="100" height="80" fill="red"/></svg>')
            report=cs.validate_result(p,(100,80))
            self.assertEqual(report["status"],"PASS")
            with self.assertRaises(ValueError):
                cs.validate_result(p,(100,81))
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80"><image href="data:image/png;base64,A"/></svg>')
            with self.assertRaises(ValueError):
                cs.validate_result(p,(100,80))
