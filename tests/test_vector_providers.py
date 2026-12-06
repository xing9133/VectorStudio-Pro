import io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
from vectorstudio.asset_library import Library
from vectorstudio.ai_scene import validate
from vectorstudio.scientific_codex import execute
from vectorstudio.deepseek_vector import generate,packet
from vectorstudio.tt_svg_import import import_svg
from vectorstudio.generated_vault import Vault

ART=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><circle cx="20" cy="20" r="14" fill="#88aacc"/></svg>'
RESULT=b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" viewBox="0 0 800 600"><g id="node-a"><ellipse cx="180" cy="200" rx="80" ry="60" fill="#88aacc"/><text x="140" y="300">Microglia</text></g><g id="node-b"><rect x="520" y="150" width="160" height="100" fill="#cceedd"/><text x="540" y="300">Outcome</text></g><g id="edge-e"><path d="M260 200 L520 200 M510 190 L520 200 L510 210" fill="none" stroke="#222222"/></g></svg>'
def scene(aid):
    return validate({"version":1,"mode":"mechanism","title":"Test","nodes":[{"id":"a","kind":"asset","label":"Microglia","asset_id":aid},{"id":"b","kind":"concept","label":"Outcome"}],"edges":[{"id":"e","source":"a","target":"b","relation":"arrow","evidence":"hypothesis"}]})
class ProviderTests(unittest.TestCase):
    def test_deepseek_actual_svg_mock_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"lib");aid,_=lib.add(ART,"Microglia")
            ref=p/"ref.png";Image.new("RGB",(800,600),"white").save(ref)
            payload={"status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":RESULT.decode()}]}],"usage":{"input_tokens":100,"output_tokens":200}}
            response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(payload).encode()
            with patch.dict(os.environ,{"DEEPSEEK_API_KEY":"fake-key"}),patch("vectorstudio.deepseek_vector.urllib.request.build_opener") as opener:
                opener.return_value.open.return_value=response
                report=execute(scene(aid),p/"out",library=lib,provider="deepseek",mode="reconstruct",reference=ref,consent=True)
                self.assertTrue(report["visible_group_and_label_check"]);self.assertEqual(report["usage"]["output_tokens"],200)
                req=opener.return_value.open.call_args.args[0];body=json.loads(req.data)
                self.assertEqual(req.full_url,"https://api.deepseek.com/responses")
                self.assertEqual(body["max_output_tokens"],16384);self.assertFalse(body["store"])
                self.assertNotIn("fake-key",req.data.decode());self.assertNotIn("tools",body)
                self.assertEqual(body["input"][0]["content"][1]["type"],"input_image")
                with self.assertRaises(ValueError):execute(scene(aid),p/"invalid",library=lib,provider="deepseek",model="deepseek-v4-pro",reference=ref,consent=True)
                self.assertEqual(opener.return_value.open.call_count,1)
    def test_tt_svg_local_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"lib");svg=p/"figure.svg";svg.write_bytes(RESULT)
            _,first=import_svg(svg,lib);_,second=import_svg(svg,lib)
            self.assertEqual(first["cache_directory"],second["cache_directory"])
            self.assertEqual((Path(first["cache_directory"])/"original.svg").read_bytes(),RESULT)
            self.assertEqual(first["live_text_count"],2)
            with self.assertRaises(ValueError):import_svg(svg,lib,purpose="asset",query="Cell",prompt="Draw one cell")
            svg.write_bytes(ART)
            _,a=import_svg(svg,lib,purpose="asset",query="Special cell",prompt="One cell")
            _,b=import_svg(svg,lib,purpose="asset",query="Special cell",prompt="One cell")
            self.assertEqual(a["candidate"]["id"],b["candidate"]["id"])
            result=Vault(lib).review(a["candidate"]["id"],"approve",confirmed=True)
            self.assertTrue(lib.get(result["asset_id"]))
            self.assertFalse(result["publication_ready"])
            svg.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><image href="data:image/png;base64,abc" width="40" height="40"/></svg>')
            with self.assertRaises(ValueError):import_svg(svg,lib)
if __name__=="__main__":unittest.main()
