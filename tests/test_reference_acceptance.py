import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument
from vectorstudio.reference_acceptance import run,region_list

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400"><g id="node-a"><rect id="body" x="80" y="80" width="100" height="80" fill="#88aacc"/><text id="label" x="80" y="200" font-size="20">ATP8A1</text></g><rect id="other" x="400" y="100" width="100" height="80" fill="#cceedd"/></svg>'
class AcceptanceTests(unittest.TestCase):
    def test_real_render_and_local_metric(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);original=p/"original.svg";original.write_bytes(SVG)
            ref=p/"ref.png";SVGDocument(original).preview().save(ref)
            edited=p/"edited.svg";edited.write_bytes(SVG.replace(b"#88aacc",b"#cc8866"))
            r=run(ref,p/"result",candidates=[("exact",original),("changed",edited)],pending=["Codex-live"],regions=[{"name":"changed region","box":[60,60,200,180]},{"name":"untouched region","box":[390,80,520,200]}],expected_labels=["ATP8A1","FOSL1"])
            rows={x["candidate"]:x for x in r["rows"]}
            self.assertAlmostEqual(rows["exact"]["full_resolution_rgb_ssim"],1)
            self.assertLess(rows["changed"]["region_metrics"][0]["full_resolution_rgb_ssim"],1)
            self.assertAlmostEqual(rows["changed"]["region_metrics"][1]["full_resolution_rgb_ssim"],1)
            self.assertEqual(rows["exact"]["editor"]["exact_expected_live_label_matches"],{"ATP8A1":1,"FOSL1":0})
            self.assertEqual(rows["Codex-live"],{"candidate":"Codex-live","status":"not_measured"})
            self.assertFalse(r["publication_ready"])
            self.assertTrue((p/"result"/"comparison.png").exists())
            with self.assertRaises(ValueError):run(ref,p/"result",candidates=[("exact",original)])
    def test_invalid_region(self):
        with self.assertRaises(ValueError):region_list([{"name":"outside","box":[0,0,601,400]}],(600,400))
if __name__=="__main__":unittest.main()
