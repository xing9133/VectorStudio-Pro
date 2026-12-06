import json,unittest,io,time
from copy import deepcopy
from unittest.mock import patch
from PIL import Image
from vectorstudio.complex_scene import validate
from vectorstudio.complex_layout import build
from vectorstudio.composition_quality import audit,crossing,shared
from vectorstudio.composition_feedback import revised_geometry,optimize,propose
from vectorstudio.orthogonal_router import adaptive_route,clear
from vectorstudio.siwc import Session,REQUIRED

def fixture():
    return validate({"version":1,"canvas":[900,640],"regions":[{"id":"P","parent":"canvas","kind":"panel","label":"Panel","box":[0,0,1,1]}],
      "scene":{"version":1,"mode":"mechanism","title":"Illustrative review","nodes":[{"id":"a","kind":"concept","label":"Protein A"},{"id":"b","kind":"concept","label":"Protein B"}],
      "edges":[{"id":"e1","source":"a","target":"b","relation":"inhibition","evidence":"hypothesis","label":"Hypothesis"}]},
      "placements":[{"node":"a","region":"P","box":[.10,.2,.40,.30]},{"node":"b","region":"P","box":[.20,.2,.40,.30]}]})
def improved(spec):
    r={k:deepcopy(spec[k]) for k in ("canvas","regions","placements")}
    r["placements"][1]["box"]=[.56,.60,.36,.24]
    return r
class FeedbackTests(unittest.TestCase):
    def test_route_reaches_footprints(self):
        b={"a":(100,200,180,260),"b":(600,200,680,260),"o":(300,150,450,320)}
        p,g=adaptive_route("a","b",b,(800,500))
        self.assertTrue(p[0][0] in (100,180) or p[0][1] in (200,260))
        self.assertTrue(p[-1][0] in (600,680) or p[-1][1] in (200,260))
        self.assertTrue(all(clear(u,v,[b["o"]]) for u,v in zip(p,p[1:])))
    def test_no_scientific_mutation(self):
        spec=fixture();proposal=improved(spec)
        good=revised_geometry(spec,json.dumps(proposal))
        self.assertEqual(good["scene"],spec["scene"])
        bad=deepcopy(proposal);bad["regions"][0]["label"]="Different biological label"
        with self.assertRaises(ValueError):revised_geometry(spec,json.dumps(bad))
        with self.assertRaises(ValueError):revised_geometry(spec,json.dumps({**proposal,"edges":[]}))
    def test_diagnostic_and_revision_loop(self):
        spec=fixture();doc,report=build(spec)
        q=audit(spec,doc,report)
        self.assertGreater(q["counts"].get("node_overlap",0),0)
        self.assertFalse(q["publication_ready"])
        candidate,doc,report=optimize(spec,None,lambda s,p,q:json.dumps(improved(s)),rounds=1)
        self.assertTrue(report["revision_history"][1]["accepted"])
        self.assertEqual(candidate["scene"],spec["scene"])
        self.assertEqual(report["quality"]["counts"].get("node_overlap",0),0)
        self.assertEqual(report["quality"]["counts"].get("missing_relation",0),0)
        self.assertEqual(report["quality"]["counts"].get("missing_relation_label",0),0)
        orig,_,report=optimize(spec,None,lambda s,p,q:json.dumps({k:s[k] for k in ("canvas","regions","placements")}),rounds=2)
        self.assertEqual(orig,spec);self.assertFalse(report["revision_history"][1]["accepted"])
        self.assertTrue(crossing((0,5),(10,5),(5,0),(5,10)))
        self.assertTrue(shared((0,5),(10,5),(3,5),(8,5)))
    def test_mock_visual_request(self):
        spec=fixture();raw=json.dumps(improved(spec));q={"issues":[],"print_width_mm":180}
        events=b"data: "+json.dumps({"type":"response.output_text.delta","delta":raw}).encode()+b"\n"+b'data: {"type":"response.completed"}\n'
        session=Session("test",time.time()+600,frozenset(REQUIRED),"fake-token")
        with patch("vectorstudio.composition_feedback.http.client.HTTPSConnection") as conn:
            with self.assertRaises(ValueError):propose(spec,Image.new("RGB",(100,60)),q,session,"test")
            conn.assert_not_called()
            response=io.BytesIO(events);response.status=200
            conn.return_value.getresponse.return_value=response
            out=propose(spec,Image.new("RGB",(100,60)),q,session,"test",consent=True)
            self.assertEqual(revised_geometry(spec,out)["scene"],spec["scene"])
            body=json.loads(conn.return_value.request.call_args.args[2])
            self.assertFalse(body["store"])
            self.assertEqual(body["input"][0]["content"][1]["type"],"input_image")
            self.assertNotIn("fake-token",json.dumps(body))
if __name__=="__main__":unittest.main()
