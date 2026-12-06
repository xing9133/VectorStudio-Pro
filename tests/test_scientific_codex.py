import tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from PIL import Image
from vectorstudio.scientific_codex import stage,execute,inspect_result
from vectorstudio.asset_library import Library
from vectorstudio.ai_scene import validate
from vectorstudio import codex_skill as bridge

ART=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><circle cx="20" cy="20" r="14" fill="#88aacc"/></svg>'
RESULT=b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" viewBox="0 0 800 600"><g id="node-a"><ellipse cx="180" cy="200" rx="80" ry="60" fill="#88aacc"/><text x="140" y="300">Microglia</text></g><g id="node-b"><rect x="520" y="150" width="160" height="100" fill="#cceedd"/><text x="540" y="300">Outcome</text></g><g id="edge-e"><path d="M260 200 L520 200 M510 190 L520 200 L510 210" fill="none" stroke="#222222"/></g></svg>'
def scene(aid):
    return validate({"version":1,"mode":"mechanism","title":"Test","nodes":[{"id":"a","kind":"asset","label":"Microglia","asset_id":aid},{"id":"b","kind":"concept","label":"Outcome"}],"edges":[{"id":"e","source":"a","target":"b","relation":"arrow","evidence":"hypothesis"}]})
class UnifiedCodexTests(unittest.TestCase):
    def test_modes_and_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"lib");aid,_=lib.add(ART,"Microglia")
            ref=p/"ref.png";Image.new("RGB",(800,600),"white").save(ref)
            for mode in ("original","reconstruct"):
                w=p/mode;w.mkdir()
                task=stage(w,scene(aid),lib,mode=mode,canvas=(800,600),reference=ref if mode=="reconstruct" else None)
                self.assertEqual(task["canvas"],[800,600]);self.assertEqual(len(task["assets"]),1)
                self.assertTrue((w/"assets"/(aid+".svg")).is_file())
                self.assertEqual((w/"input.png").exists(),mode=="reconstruct")
                result=w/"result.svg";result.write_bytes(RESULT)
                doc,report=inspect_result(result,task)
                self.assertTrue(report["scene_groups_verified"])
                self.assertFalse(report["scientific_identity_verified"])
                self.assertEqual(doc.preview().size,(800,600))
                result.write_bytes(RESULT.replace(b'node-b',b'node-missing'))
                with self.assertRaises(ValueError):inspect_result(result,task)
    def test_guarded_executor_and_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"lib");aid,_=lib.add(ART,"Microglia")
            with self.assertRaises(ValueError):execute(scene(aid),p/"out",library=lib)
            def run(binary,work,home,python,**kw):
                self.assertFalse(kw["allow_api_keys"]);self.assertFalse(kw["reference"])
                (work/"result.svg").write_bytes(RESULT)
            with patch.object(bridge,"executable",return_value=p/"codex"),patch.object(bridge,"doctor",return_value={"version":"mock"}),patch.object(bridge,"run_codex",side_effect=run):
                report=execute(scene(aid),p/"out",library=lib,canvas=(800,600),consent=True)
            self.assertTrue(report["scene_groups_verified"]);self.assertTrue((p/"out"/"drawing.svg").is_file())
    def test_shared_runner_no_api_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"result.svg").write_bytes(RESULT)
            with patch.dict(os.environ,{"OPENAI_API_KEY":"fake","CODEX_API_KEY":"fake"}),patch.object(bridge.subprocess,"run",return_value=SimpleNamespace(returncode=0)) as call:
                bridge.run_codex(p/"codex",p,p,p/"python",prompt="test",reference=False,allow_api_keys=False)
                self.assertNotIn("--image",call.call_args.args[0]);self.assertNotIn("OPENAI_API_KEY",call.call_args.kwargs["env"])
                self.assertIn("workspace-write",call.call_args.args[0])
if __name__=="__main__":unittest.main()
