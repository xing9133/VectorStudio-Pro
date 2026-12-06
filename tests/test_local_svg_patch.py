import json,tempfile,unittest,io
from pathlib import Path
from unittest.mock import patch
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.local_svg_patch import scope,plan,apply,parse
from vectorstudio.siwc_svg_edit import propose
from vectorstudio.siwc import Session,REQUIRED
import time
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400"><g id="cell"><ellipse id="body" cx="160" cy="160" rx="60" ry="40" fill="#88aacc"/><text id="label" x="110" y="230" font-size="20">Protein A</text></g><rect id="other" x="400" y="100" width="100" height="80" fill="#cceedd"/></svg>'
class LocalEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)/"source.svg";self.p.write_bytes(SVG)
        self.doc=SVGDocument(self.p)
    def tearDown(self):self.tmp.cleanup()
    def patch(self,a,*ops):return {"base_revision":a["base_revision"],"operations":list(ops)}
    def test_precise_style_edit_and_native_undo(self):
        d=self.doc;before=xml(d.root);a=scope(d,["body"])
        r=plan(d,a,self.patch(a,{"op":"style","id":"body","value":{"fill":"#cc8866"}}))
        self.assertEqual(before,xml(d.root));self.assertTrue(r["report"]["outside_region_rgba_exact"])
        self.assertNotEqual(r["before"].tobytes(),r["after"].tobytes())
        with self.assertRaises(ValueError):apply(d,r)
        apply(d,r,confirmed=True);self.assertEqual(d.nodes["body"].get("fill"),"#cc8866")
        self.assertEqual(d.nodes["other"].get("fill"),"#cceedd")
        self.assertTrue(d.undo());self.assertEqual(before,xml(d.root));self.assertEqual(self.p.read_bytes(),SVG)
    def test_scope_and_stale_rejected(self):
        d=self.doc;a=scope(d,["body"],padding=5)
        for op in ({"op":"style","id":"other","value":{"fill":"#ffffff"}},{"op":"move","id":"body","value":[70,0]},{"op":"style","id":"body","value":{"opacity":0}}):
            with self.assertRaises(ValueError):plan(d,a,self.patch(a,op))
        with self.assertRaises(ValueError):scope(d,["cell","body"])
        d.style("other",fill="#ffffff")
        with self.assertRaises(ValueError):plan(d,a,self.patch(a,{"op":"style","id":"body","value":{"fill":"#cc8866"}}))
    def test_explicit_label_only(self):
        d=self.doc;a=scope(d,["label"],padding=40,labels={"label":"Protein B"})
        with self.assertRaises(ValueError):plan(d,a,self.patch(a,{"op":"text","id":"label","value":"Invented"}))
        r=plan(d,a,self.patch(a,{"op":"text","id":"label","value":"Protein B"}))
        apply(d,r,confirmed=True);self.assertEqual(d.nodes["label"].text,"Protein B")
        self.assertTrue(d.undo());self.assertEqual(d.nodes["label"].text,"Protein A")
        with self.assertRaises(ValueError):parse('{"base_revision":"a","base_revision":"b","operations":[]}')
    def test_shared_reference_rejected(self):
        self.p.write_bytes(SVG.replace(b"</svg>",b'<use href="#body" transform="translate(250 100)"/></svg>'))
        d=SVGDocument(self.p)
        with self.assertRaises(ValueError):scope(d,["body"])
    def test_mock_visual_proposal(self):
        d=self.doc;a=scope(d,["body"])
        raw=json.dumps(self.patch(a,{"op":"style","id":"body","value":{"fill":"#cc8866"}}))
        events=b"data: "+json.dumps({"type":"response.output_text.delta","delta":raw}).encode()+b"\n"+b'data: {"type":"response.completed"}\n'
        session=Session("test",time.time()+600,frozenset(REQUIRED),"fake-token")
        with patch("vectorstudio.siwc_svg_edit.http.client.HTTPSConnection") as conn:
            with self.assertRaises(ValueError):propose(d,a,"Warm color",session,"test")
            conn.assert_not_called()
            response=io.BytesIO(events);response.status=200;conn.return_value.getresponse.return_value=response
            _,result=propose(d,a,"Warm color",session,"test",consent=True)
            self.assertTrue(result["report"]["untouched_xml_preserved"])
            body=json.loads(conn.return_value.request.call_args.args[2])
            self.assertFalse(body["store"]);self.assertEqual(body["input"][0]["content"][1]["type"],"input_image")
            self.assertNotIn("fake-token",json.dumps(body))
if __name__=="__main__":unittest.main()
