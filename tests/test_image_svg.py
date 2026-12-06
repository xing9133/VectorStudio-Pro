import base64,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from vectorstudio.image_svg import generate,accept_svg,store_asset,art_prompt
from vectorstudio.asset_library import Library
from vectorstudio.svg_document import SVGDocument
from vectorstudio.ai_layout import build

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80"><defs><linearGradient id="grad"><stop offset="0" stop-color="#DDEEFF"/><stop offset="1" stop-color="#557799"/></linearGradient></defs><g id="cell"><ellipse cx="50" cy="40" rx="38" ry="28" fill="url(#grad)"/><circle cx="50" cy="40" r="12" fill="#8899AA"/></g></svg>'
class ImageSVGTests(unittest.TestCase):
    def test_mock_direct_svg_request_and_roundtrip(self):
        response=MagicMock()
        response.__enter__.return_value.read.return_value=json.dumps({"output_format":"svg","data":[{"b64_json":base64.b64encode(SVG).decode()}]}).encode()
        with patch.dict(os.environ,{"OPENAI_API_KEY":"test-key"}),patch("vectorstudio.image_svg.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value=response
            with self.assertRaises(ValueError):generate("A cell")
            opener.assert_not_called()
            doc,report,data=generate("A cell",consent=True,purpose="asset")
            request=opener.return_value.open.call_args.args[0]
            body=json.loads(request.data)
            self.assertEqual(body["output_format"],"svg")
            self.assertEqual(body["n"],1)
            self.assertEqual(body["model"],"gpt-image-2.6-sunburst")
            self.assertNotIn("test-key",request.data.decode())
            self.assertEqual(report["raster_nodes"],0)
            self.assertEqual(report["gradients"],1)
            self.assertFalse(report["semantic_grouping_verified"])
            self.assertEqual(data,SVG)
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"cell.svg";doc.export(path)
                self.assertEqual(SVGDocument(path).preview().tobytes(),doc.preview().tobytes())
    def test_reject_raster_external_and_active_content(self):
        for body in ('<image href="data:image/png;base64,AAAA" width="100" height="100"/>','<script>alert(1)</script>','<rect width="10" height="10" fill="url(https://example.invalid/x)"/>'):
            data=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'+body+'</svg>').encode()
            with self.subTest(body=body):
                with self.assertRaises(ValueError):accept_svg(data)
        self.assertIn("no text",art_prompt("cell",purpose="asset"))
    def test_generated_asset_reused_in_native_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);key,new=store_asset(lib,SVG,"Illustrative cell","gpt-image-2.6-sunburst")
            self.assertTrue(new)
            scene={"version":1,"mode":"graphical_abstract","title":"Illustration fixture","nodes":[
              {"id":"cell","kind":"asset","label":"Cell","asset_id":key},
              {"id":"outcome","kind":"concept","label":"Outcome"}],
              "edges":[{"id":"e1","source":"cell","target":"outcome","relation":"line","evidence":"illustrative"}]}
            from vectorstudio.ai_patch import revision
            from vectorstudio.image_scene_bridge import bind
            original={**scene,"nodes":[{"id":"cell","kind":"microglia_pro","label":"Cell"},scene["nodes"][1]]}
            bound=bind(original,"cell",lib,key,base_revision=revision(original))
            from vectorstudio.ai_scene import validate
            self.assertEqual(bound["edges"],validate(original)["edges"])
            self.assertEqual(bound["nodes"][0]["label"],"Cell")
            self.assertEqual(original["nodes"][0]["kind"],"microglia_pro")
            with self.assertRaises(ValueError):bind(original,"cell",lib,key,base_revision="stale")
            doc,report=build(bound,lib)
            self.assertEqual(report["assets"][0]["asset_id"],key)
            self.assertTrue(report["assets"][0]["publication_license_review_required"])
            self.assertFalse(report["edges"][0]["dynamic"])
            self.assertNotIn(b"<image",__import__("vectorstudio.svg_document",fromlist=["xml"]).xml(doc.root))

if __name__=="__main__":unittest.main()
