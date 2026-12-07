import io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
from vectorstudio.svg_document import SVGDocument,render
from vectorstudio.semantic_regions import same
from vectorstudio.semantic_ai import propose,apply_reviewed,normalize_reply,save_proposal
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300"><rect id="background" width="400" height="300" fill="#ffffff"/><circle id="one" cx="65" cy="65" r="20" fill="#88aacc"/><rect id="two" x="240" y="150" width="30" height="30" fill="#cc8866"/></svg>'
REPLY={"regions":[{"id":"unknown-1","label":"Previously unseen chromatin assembly","polygon":[[90,110],[240,110],[240,320],[90,320]]},{"id":"unknown-2","label":"Arbitrary synthetic organ","polygon":[[570,450],[725,450],[725,655],[570,655]]}],"unresolved":["Overlapping illustration needs review"]}
class SemanticAITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.svg=self.p/"input.svg";self.svg.write_bytes(SVG)
        self.ref=self.p/"reference.png";SVGDocument(self.svg).preview().save(self.ref)
    def tearDown(self):self.tmp.cleanup()
    def test_codex_proposal_review_apply(self):
        def run(binary,work,home,python,**kwargs):
            self.assertEqual(kwargs["artifact"],"regions.json");self.assertFalse(kwargs["allow_api_keys"])
            self.assertFalse((work/"input.svg").exists());self.assertTrue((work/"input.png").exists())
            (work/"regions.json").write_text(json.dumps(REPLY))
        with patch("vectorstudio.semantic_ai.bridge.executable",return_value=self.p/"codex"),patch("vectorstudio.semantic_ai.bridge.doctor",return_value={"version":"mock"}),patch("vectorstudio.semantic_ai.bridge.run_codex",side_effect=run) as call:
            with self.assertRaises(ValueError):propose(self.ref,self.svg)
            call.assert_not_called()
            m,t,im=propose(self.ref,self.svg,consent=True)
        self.assertEqual(m["regions"][0]["label"],REPLY["regions"][0]["label"])
        self.assertEqual(m["unresolved"],REPLY["unresolved"])
        save_proposal(self.p/"review",m,t,im)
        with self.assertRaises(ValueError):apply_reviewed(self.ref,self.svg,m)
        root,report=apply_reviewed(self.ref,self.svg,m,confirmed=True)
        self.assertTrue(same(SVGDocument(self.svg).preview(),render(root)))
        self.assertEqual([r["status"] for r in report["regions"]],["partial_group","partial_group"])
        self.assertFalse(report["complete_object_extraction_verified"])
        self.svg.write_bytes(SVG.replace(b"#88aacc",b"#88bbcc"))
        with self.assertRaises(ValueError):apply_reviewed(self.ref,self.svg,m,confirmed=True)
    def test_deepseek_vision_transport(self):
        payload={"status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":json.dumps(REPLY)}]}],"usage":{"output_tokens":45}}
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(payload).encode()
        with patch.dict(os.environ,{"DEEPSEEK_API_KEY":"fake-key"}),patch("vectorstudio.semantic_ai.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value=response
            m,t,im=propose(self.ref,self.svg,provider="deepseek",consent=True)
            req=opener.return_value.open.call_args.args[0];body=json.loads(req.data)
            self.assertEqual(body["model"],"deepseek-flash")
            self.assertFalse(body["store"]);self.assertEqual(body["max_output_tokens"],8192)
            self.assertNotIn("fake-key",req.data.decode());self.assertNotIn("tools",body)
            self.assertEqual(t["usage"]["output_tokens"],45);self.assertEqual(opener.return_value.open.call_count,1)
    def test_invalid_and_abstaining_proposals(self):
        for bad in ({"regions":[{**REPLY["regions"][0],"polygon":[[0,0],[2000,0],[0,100]]}],"unresolved":[]},{"regions":[REPLY["regions"][0],{**REPLY["regions"][0],"id":"overlap"}],"unresolved":[]},{"regions":[],"unresolved":[],"svg":"bad"}):
            with self.assertRaises(ValueError):normalize_reply(bad,(400,300))
        self.assertEqual(normalize_reply({"regions":[],"unresolved":["No isolated objects"]},(400,300)),([],["No isolated objects"]))
    def test_localization_matching(self):
        from vectorstudio.semantic_evaluation import evaluate
        targets=[{"id":"a","label":"cell","polygon":[[20,20],[60,20],[60,60],[20,60]]},{"id":"b","label":"organelle","polygon":[[120,120],[160,120],[160,160],[120,160]]}]
        proposals=[{**targets[0],"id":"p","label":"unknown"},{"id":"q","label":"other","polygon":[[220,20],[260,20],[260,60],[220,60]]}]
        r=evaluate(proposals,targets,(400,300))
        self.assertEqual(r["matched_targets"],1)
        self.assertEqual(r["target_localization_recall"],.5)
        self.assertEqual(r["mean_matched_iou"],1.)
        self.assertEqual(r["unmatched_proposal_ids"],["q"])
        self.assertFalse(r["label_correctness_verified"])
        self.assertEqual(evaluate([],targets,(400,300))["matched_targets"],0)

    def test_external_reply_import(self):
        from vectorstudio.semantic_ai import import_reply
        reply=self.p/"reply.json";reply.write_text(json.dumps(REPLY))
        with patch("vectorstudio.semantic_ai.codex_proposal") as c,patch("vectorstudio.semantic_ai.deepseek_proposal") as d:
            m,t,_=import_reply(self.ref,self.svg,reply)
            c.assert_not_called();d.assert_not_called()
        self.assertFalse(t["actual_model_requested"])
        self.assertFalse(t["model_provenance_verified"])
        self.assertTrue(m["review_required"])
        self.assertEqual(len(m["regions"]),2)
        with self.assertRaises(ValueError):apply_reviewed(self.ref,self.svg,m)
        reply.write_text(json.dumps({**REPLY,"script":"bad"}))
        with self.assertRaises(ValueError):import_reply(self.ref,self.svg,reply)

if __name__=="__main__":unittest.main()
