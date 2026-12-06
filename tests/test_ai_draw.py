import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from vectorstudio.ai_scene import validate,loads
from vectorstudio.ai_templates import mechanism,workflow
from vectorstudio.ai_layout import build
from vectorstudio.ai_patch import apply,revision
from vectorstudio.ai_provider import propose,request_config
from vectorstudio.ai_assets import candidates
from vectorstudio.asset_library import Library

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="red"/></svg>'
class SceneTests(unittest.TestCase):
    def test_explicit_relations_and_validation(self):
        scene=mechanism("Hypothesis","? A -| B\nB -> C")
        self.assertEqual([e["evidence"] for e in scene["edges"]],["hypothesis","supplied"])
        self.assertEqual(scene["nodes"][0]["kind"],"concept")
        doc,report=build(scene)
        self.assertEqual(len(report["edges"]),2)
        self.assertFalse(report["publication_ready"])
        self.assertTrue(all(e["dynamic"] for e in report["edges"]))
        self.assertRaises(ValueError,loads,'{"version":1,"version":1}')
        for bad in ("A -> B -> C","A -> A","A has an unknown role in B"):
            with self.assertRaises(ValueError):mechanism("Test",bad)
        invalid={**scene,"file":"secret"}
        with self.assertRaises(ValueError):validate(invalid)
        invalid={**scene,"edges":[{**scene["edges"][0],"target":"missing"}]}
        with self.assertRaises(ValueError):validate(invalid)

    def test_local_assets_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp)
            key,_=lib.add(SVG,"Microglia",provenance="Test artwork",license="CC0 test fixture")
            self.assertEqual(candidates(lib,"小胶质细胞")[0]["asset_id"],key)
            scene=mechanism("Asset example","A -> B")
            scene["nodes"][0]={"id":"n1","kind":"asset","label":"Cell","asset_query":"小胶质细胞"}
            doc,report=build(scene,lib)
            self.assertEqual(report["assets"][0]["asset_id"],key)
            self.assertFalse(report["edges"][0]["dynamic"])
            self.assertTrue(report["assets"][0]["publication_license_review_required"])
            bad={**scene,"nodes":[{**scene["nodes"][0],"asset_id":"f"*64},scene["nodes"][1]]}
            with self.assertRaises(ValueError):build(bad,lib)

    def test_scene_revision_no_mutation_and_overlap_warning(self):
        scene=workflow("Workflow",["Collect","Analyze"])
        p={"base_revision":revision(scene),"operations":[{"op":"label","id":"n2","value":"Validate"},{"op":"position","id":"n1","value":[.4,.5]}]}
        new=apply(scene,p)
        self.assertEqual(new["nodes"][1]["label"],"Validate")
        self.assertEqual(scene["nodes"][1]["label"],"Analyze")
        with self.assertRaises(ValueError):apply(new,p)
        scene["nodes"][0]["position"]=[.45,.5];scene["nodes"][1]["position"]=[.48,.5];scene["edges"]=[]
        _,report=build(scene)
        self.assertTrue(any(w["code"]=="node_overlap" for w in report["warnings"]))

    def test_model_adapter_mock_explicit_consent_and_validation(self):
        response=MagicMock()
        scene=mechanism("Illustrative","A -> B")
        response.__enter__.return_value.read.return_value=json.dumps({"choices":[{"message":{"content":json.dumps(scene)}}]}).encode()
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test-key"}),patch("vectorstudio.ai_provider.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value=response
            with self.assertRaises(ValueError):propose("A -> B",provider="openai",model="test")
            opener.assert_not_called()
            result=propose("A -> B",provider="openai",model="test",consent=True)
            self.assertEqual(result,scene)
            request=opener.return_value.open.call_args.args[0]
            body=json.loads(request.data)
            self.assertEqual(body["messages"][1]["content"],"A -> B")
            self.assertNotIn("test-key",request.data.decode())
            self.assertEqual(request.full_url,"https://api.openai.com/v1/chat/completions")
        with self.assertRaises(ValueError):request_config("compatible","http://example.invalid/chat/completions","KEY")
        with self.assertRaises(ValueError):request_config("openai","https://example.invalid/chat/completions",None)

if __name__=="__main__":unittest.main()
