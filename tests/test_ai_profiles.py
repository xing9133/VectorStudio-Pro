"""Non-secret config and actual synthetic capability-probe contracts."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from vectorstudio.ai_profiles import Profile,load_profiles,save_profiles,probe
from vectorstudio import ocr


class AIProfileTests(unittest.TestCase):
    def test_separate_profiles_roundtrip_without_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"config.json"
            settings={"vision":Profile("https://example.invalid/v1","vision-test"),
                      "edit":Profile("https://another.invalid/v1","image-edit")}
            save_profiles(settings,p)
            self.assertEqual(load_profiles(p),settings)
            self.assertEqual(set(json.loads(p.read_text())["vision"]),{"base_url","model"})
            bad=json.loads(p.read_text())
            bad["vision"]["api_key"]="secret"
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError): load_profiles(p)
    def test_probe_requires_consent_and_uses_only_synthetic_image(self):
        profile=Profile("https://example.invalid/v1","test-model")
        def fake(source,out,config,key,*,consent):
            from PIL import Image
            with Image.open(source) as image:
                self.assertEqual(image.size,(1024,1024))
            self.assertEqual(source.name,"synthetic.png")
            ocr._write_json(out,{"text_elements":[{"content":"TEST 123"}]})
        with patch("vectorstudio.ai_profiles.suggest",side_effect=fake) as call:
            with self.assertRaises(ValueError): probe(profile,"vision","key")
            call.assert_not_called()
            report=probe(profile,"vision","key",consent=True)
            self.assertTrue(report["expected_label_found"])
            self.assertFalse(report["scientific_fidelity_verified"])
