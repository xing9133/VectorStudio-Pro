import io,json,sqlite3,tempfile,time,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import MagicMock,patch
from PIL import Image
from vectorstudio.ai_templates import mechanism
from vectorstudio.ai_scene import validate
from vectorstudio.siwc import Session,REQUIRED
from vectorstudio.siwc_layout import placement_patch,propose_layout
from vectorstudio.asset_library import Library
from vectorstudio.asset_biocartoon import FIELDS
from vectorstudio.chatgpt_artwork_batch import batch,instructions,import_reference,bind_reviewed

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><ellipse cx="10" cy="10" rx="8" ry="6" fill="#AACCAA"/></svg>'
class SubscriptionLayoutTests(unittest.TestCase):
    def test_constrained_patch(self):
        scene=mechanism("Hypothesis","? A -| B")
        raw=json.dumps({"palette":"cool","positions":{"n1":[.25,.4],"n2":[.75,.6]}})
        revised,p=placement_patch(scene,raw)
        self.assertEqual(revised["edges"],scene["edges"])
        self.assertEqual(revised["nodes"][0]["label"],scene["nodes"][0]["label"])
        self.assertNotIn("position",scene["nodes"][0])
        with self.assertRaises(ValueError):placement_patch(scene,'{"palette":"cool","positions":{"n1":[.2,.4]}}')
        with self.assertRaises(ValueError):placement_patch(scene,'{"palette":"cool","positions":{},"edges":[]}')
    def test_official_transport_mock(self):
        scene=mechanism("Hypothesis","? A -| B")
        raw=json.dumps({"palette":"cool","positions":{"n1":[.25,.4],"n2":[.75,.6]}})
        events=b"data: "+json.dumps({"type":"response.output_text.delta","delta":raw}).encode()+b"\n"+b'data: {"type":"response.completed"}\n'
        session=Session("test",time.time()+600,frozenset(REQUIRED),"test-token")
        with patch("vectorstudio.siwc_layout.http.client.HTTPSConnection") as connection:
            with self.assertRaises(ValueError):propose_layout(scene,session,"test-model")
            connection.assert_not_called()
            response=io.BytesIO(events);response.status=200
            conn=connection.return_value;conn.getresponse.return_value=response
            revised,_=propose_layout(scene,session,"test-model",consent=True,preview=Image.new("RGB",(80,60),"white"))
            self.assertEqual(revised["edges"],scene["edges"])
            args=conn.request.call_args.args;body=json.loads(args[2])
            self.assertEqual(args[1],"/v1/responses");self.assertFalse(body["store"]);self.assertTrue(body["stream"])
            self.assertEqual(body["input"][0]["content"][1]["type"],"input_image")
            self.assertNotIn("test-token",args[2].decode());conn.close.assert_called_once()
class ManualBatchTests(unittest.TestCase):
    def test_batch_missing_only_and_bind(self):
        scene=validate({"version":1,"mode":"mechanism","title":"Illustration","nodes":[
            {"id":"missing","kind":"asset","label":"Special illustration","asset_query":"unique nonexistent specimen"},
            {"id":"cell","kind":"microglia","label":"Cell"}],"edges":[]})
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(Path(tmp)/"lib");lib.add(SVG,"Microglia")
            _,absent=batch(scene,lib);self.assertEqual(absent["jobs"],[])
            path=lib.root/"catalogs"/"biocartoon.sqlite";path.parent.mkdir(exist_ok=True)
            with closing(sqlite3.connect(path)) as c,c:c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
            prepared,manifest=batch(scene,lib)
            self.assertEqual([j["node"] for j in manifest["jobs"]],["missing"])
            self.assertEqual(manifest["network_requests"],0)
            self.assertIn("separate images",instructions(manifest))
            path=Path(tmp)/"reviewed.svg";path.write_bytes(SVG)
            new,updated=bind_reviewed(prepared,manifest,"missing",lib,path,reviewed=True)
            self.assertEqual(new["edges"],prepared["edges"])
            self.assertEqual(updated["jobs"][0]["status"],"bound_svg")
            self.assertNotIn("Task missing:",instructions(updated))
            png=Path(tmp)/"original.png";Image.new("RGB",(30,30),"white").save(png)
            report=import_reference(png,Path(tmp)/"reference.png")
            self.assertFalse(report["editable_vector"])
if __name__=="__main__":unittest.main()
