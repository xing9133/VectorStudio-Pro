import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.reference_repair import authorize,candidate_plan,repair,semantic_group,save_bundle
from vectorstudio.local_svg_patch import apply

SOURCE=b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400"><rect id="target" x="80" y="80" width="100" height="80" fill="#0000ff"/><rect id="other" x="400" y="100" width="100" height="80" fill="#cceedd"/></svg>'
class ReferenceRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
        (self.p/"source.svg").write_bytes(SOURCE)
        self.doc=SVGDocument(self.p/"source.svg")
        (self.p/"reference.svg").write_bytes(SOURCE.replace(b"#0000ff",b"#ee3322"))
        SVGDocument(self.p/"reference.svg").preview().save(self.p/"reference.png")
        self.ref=self.p/"reference.png"
    def tearDown(self):self.tmp.cleanup()
    def write_candidate(self,a,color="#ee3322"):
        x,y,X,Y=a["crop"];w,h=X-x,Y-y
        p=self.p/"crop.svg";p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect id="red" x="{80-x}" y="{80-y}" width="100" height="80" fill="{color}"/></svg>')
        return p
    def test_true_local_fidelity_and_undo(self):
        d=self.doc;a,crop=authorize(d,"target",self.ref);before=xml(d.root)
        p=self.write_candidate(a)
        result=candidate_plan(d,a,self.ref,p)
        self.assertGreater(result["report"]["local_after"]["ssim"],result["report"]["local_before"]["ssim"])
        self.assertAlmostEqual(result["report"]["local_after"]["ssim"],1)
        self.assertTrue(result["report"]["outside_region_rgba_exact"])
        self.assertEqual(before,xml(d.root))
        bundle=save_bundle(d,result,self.p/"versions")
        self.assertTrue((bundle/"candidate.svg").exists())
        with self.assertRaises(ValueError):save_bundle(d,result,bundle)
        apply(d,result,confirmed=True);self.assertEqual(d.nodes["other"].get("fill"),"#cceedd")
        self.assertEqual(d.preview().tobytes(),SVGDocument(self.p/"reference.svg").preview().tobytes())
        self.assertTrue(d.undo());self.assertEqual(before,xml(d.root))
    def test_actual_offline_crop(self):
        result=repair(self.doc,"target",self.ref)
        self.assertEqual(result["report"]["provider"],"offline")
        self.assertLess(result["report"]["local_after"]["mae_rgb"],result["report"]["local_before"]["mae_rgb"])
        self.assertTrue(result["report"]["outside_region_rgba_exact"])
    def test_codex_candidate_mock(self):
        def run(binary,work,home,python,**kw):
            self.assertFalse(kw["allow_api_keys"]);self.assertTrue((work/"draft.svg").is_file())
            a,_=authorize(self.doc,"target",self.ref)
            (work/"result.svg").write_bytes(self.write_candidate(a).read_bytes())
        with patch("vectorstudio.reference_repair.bridge.executable",return_value=self.p/"codex"),patch("vectorstudio.reference_repair.bridge.doctor",return_value={}),patch("vectorstudio.reference_repair.bridge.run_codex",side_effect=run):
            with self.assertRaises(ValueError):repair(self.doc,"target",self.ref,provider="codex")
            r=repair(self.doc,"target",self.ref,provider="codex",consent=True)
        self.assertEqual(r["report"]["provider"],"codex")
    def test_reject_wrong_crop_and_crossing(self):
        d=self.doc;a,_=authorize(d,"target",self.ref)
        p=self.write_candidate(a,"#0000ff")
        with self.assertRaises(ValueError):candidate_plan(d,a,self.ref,p)
        Image.new("RGB",(200,200),"white").save(self.p/"wrong.png")
        with self.assertRaises(ValueError):authorize(d,"target",self.p/"wrong.png")
        (self.p/"cross.svg").write_bytes(SOURCE.replace(b'x="400"',b'x="170"'))
        with self.assertRaises(ValueError):authorize(SVGDocument(self.p/"cross.svg"),"target",self.ref)
        d.style("other",fill="#444444")
        with self.assertRaises(ValueError):candidate_plan(d,a,self.ref,self.write_candidate(a))
    def test_pixel_exact_group(self):
        d=self.doc
        # A separate compact pair, with enough spacing to stay under the
        # local selection area limit.
        (self.p/"pair.svg").write_bytes(SOURCE.replace(b'x="400"',b'x="200"'))
        d=SVGDocument(self.p/"pair.svg")
        result=semantic_group(d,["target","other"])
        self.assertTrue(result["report"]["pixel_exact"])
        apply(d,result,confirmed=True)
        self.assertIn("target",d.nodes);self.assertIn("other",d.nodes);self.assertIn(result["report"]["group_id"],d.nodes)
        self.assertTrue(d.undo())
if __name__=="__main__":unittest.main()
