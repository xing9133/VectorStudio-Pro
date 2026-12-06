import io,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from vectorstudio.asset_library import Library
from vectorstudio.generated_vault import Vault
from vectorstudio.generated_visual_index import index,similar,distance,fingerprint
from vectorstudio.chatgpt_artwork_batch import resume_pending,instructions
from vectorstudio.siwc_asset_review import shortlist,contact_sheet,parse_choice,recommend,apply_choice
from vectorstudio.siwc import Session,REQUIRED
from vectorstudio.ai_scene import validate
from vectorstudio.ai_patch import revision
from vectorstudio.ai_asset_first import plan

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><ellipse cx="20" cy="20" rx="12" ry="8" fill="#6499AA"/></svg>'
SVG2=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><circle cx="20" cy="20" r="12" fill="#AE9AC0"/></svg>'
def scene():
    return validate({"version":1,"mode":"mechanism","title":"Review","nodes":[{"id":"cell","kind":"asset","label":"Cell","asset_query":"microglia"},{"id":"target","kind":"concept","label":"Outcome"}],"edges":[{"id":"e1","source":"cell","target":"target","relation":"line","evidence":"illustrative"}]})
class VisualReuseTests(unittest.TestCase):
    def test_local_index_similar_and_pending_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);v=Vault(lib)
            jobs=[v.reserve("Distinct specimen "+str(i),"Prompt "+str(i)) for i in range(3)]
            im=Image.new("RGB",(100,100),"white");ImageDraw.Draw(im).ellipse((12,25,80,70),fill="#386A90")
            p=Path(tmp)/"a.png";im.save(p)
            q=Path(tmp)/"b.png";im.resize((200,200)).save(q)
            a=v.add_file(jobs[0]["id"],p);b=v.add_file(jobs[1]["id"],q)
            report=index(v);self.assertEqual(report["indexed"],2)
            self.assertEqual(index(v)["indexed"],0)
            self.assertIn(b["hash"],[r["hash"] for r in similar(v,a["hash"])])
            recovered=resume_pending(lib)
            self.assertEqual([r["vault_job_id"] for r in recovered["jobs"]],[jobs[2]["id"]])
            self.assertIn("check existing",instructions(recovered))
            self.assertEqual(resume_pending(lib),recovered)
    def test_approved_concept_survives_content_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);aid,_=lib.add(SVG,"Unrelated display name")
            v=Vault(lib);job=v.reserve("microglia","prompt")
            p=Path(tmp)/"reviewed.svg";p.write_bytes(SVG)
            c=v.add_file(job["id"],p)
            result=v.review(c["id"],"approve",confirmed=True)
            self.assertEqual(result["asset_id"],aid)
            self.assertEqual(v.approved("小胶质细胞"),[aid])
            s,r=plan(scene(),lib)
            self.assertEqual(s["nodes"][0]["asset_id"],aid)
            self.assertEqual(r["records"][0]["decision"],"reviewed_generated_svg")
    def test_visual_choice_and_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);lib.add(SVG,"Microglia");lib.add(SVG2,"Microglia")
            rows=shortlist(lib,"microglia");self.assertEqual(len(rows),2)
            self.assertEqual(contact_sheet(rows).size,(480,218))
            result=parse_choice('{"choice":2,"reason":"review"}',rows)
            self.assertFalse(result["scientific_identity_verified"])
            self.assertIsNone(parse_choice('{"choice":0,"reason":"none fits"}',rows)["asset_id"])
            for raw in ('{"choice":3,"reason":"fake"}','{"choice":true,"reason":"invalid"}','{"choice":1,"choice":2,"reason":"duplicate"}'):
                with self.assertRaises(ValueError):parse_choice(raw,rows)
            s=scene()
            with self.assertRaises(ValueError):apply_choice(s,"cell",lib,rows,result,base_revision=revision(s))
            new=apply_choice(s,"cell",lib,rows,result,base_revision=revision(s),confirmed=True)
            self.assertEqual(new["edges"],s["edges"]);self.assertEqual(new["nodes"][0]["label"],s["nodes"][0]["label"])
            raw='{"choice":2,"reason":"review"}'
            events=b"data: "+json.dumps({"type":"response.output_text.delta","delta":raw}).encode()+b"\n"+b'data: {"type":"response.completed"}\n'
            session=Session("test",time.time()+600,frozenset(REQUIRED),"fake-token")
            with patch("vectorstudio.siwc_asset_review.http.client.HTTPSConnection") as conn:
                with self.assertRaises(ValueError):recommend("microglia",rows,session,"test")
                conn.assert_not_called()
                response=io.BytesIO(events);response.status=200
                conn.return_value.getresponse.return_value=response
                self.assertEqual(recommend("microglia",rows,session,"test",consent=True)["choice"],2)
                body=json.loads(conn.return_value.request.call_args.args[2])
                self.assertFalse(body["store"])
                self.assertNotIn(rows[0]["asset_id"],json.dumps(body))
                self.assertEqual(body["input"][0]["content"][1]["type"],"input_image")
if __name__=="__main__":unittest.main()
