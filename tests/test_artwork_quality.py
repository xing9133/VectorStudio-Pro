import io,json,sqlite3,tempfile,time,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PIL import Image
from vectorstudio.asset_library import Library
from vectorstudio.asset_biocartoon import FIELDS,search,exact_candidates
from vectorstudio.svg_document import SVGDocument
from vectorstudio.asset_style import describe
from vectorstudio.complex_examples import example
from vectorstudio.siwc_complex import propose,reference_bytes
from vectorstudio.siwc import Session,REQUIRED
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect x="40" y="40" width="20" height="20" fill="#4488bb"/></svg>'
class ArtworkQualityTests(unittest.TestCase):
    def test_full_catalog_exact_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"catalog.sqlite"
            with closing(sqlite3.connect(p)) as c,c:
                c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
                for i in range(240):
                    c.execute("INSERT INTO assets VALUES ("+",".join("?" for _ in FIELDS)+")",(f"BA{i:04d}","bioart","BioArt","DNA fragment","Molecule","dna","CC0","","","","a.svg",""))
                for i,source in enumerate(("bioart","reactome","bioicons")):
                    c.execute("INSERT INTO assets VALUES ("+",".join("?" for _ in FIELDS)+")",(f"ZZ{i}",source,source,"DNA","Molecule","dna","CC0","","","","b.svg",""))
            self.assertFalse(any(x["title"]=="DNA" for x in search(p,"dna",limit=200,svg_only=True)))
            found=exact_candidates(p,"dna")
            self.assertEqual({x["source"] for x in found},{"bioart","reactome","bioicons"})
            self.assertEqual(len(found),3)
    def test_visible_fit_without_changing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);key,_=lib.add(SVG,"Padded artwork")
            data=lib.get(key)
            doc=SVGDocument.blank(400,400)
            a=doc.add_asset(data,(30,30,130,130))
            b=doc.add_asset(data,(230,230,330,330),visible_fit=True)
            im=doc.preview().getchannel("A")
            raw=im.crop((20,20,140,140)).getbbox()
            fitted=im.crop((220,220,340,340)).getbbox()
            self.assertGreater(fitted[2]-fitted[0],4*(raw[2]-raw[0]))
            self.assertEqual(lib.get(key),data)
            self.assertEqual(doc.nodes[a].get("data-vs-asset"),doc.nodes[b].get("data-vs-asset"))
            self.assertEqual(describe(data)["style"],"limited_color")
    def test_reference_guidance_mock(self):
        spec=example()
        raw=json.dumps({k:spec[k] for k in ("canvas","regions","placements")})
        events=b"data: "+json.dumps({"type":"response.output_text.delta","delta":raw}).encode()+b"\n"+b'data: {"type":"response.completed"}\n'
        session=Session("test",time.time()+600,frozenset(REQUIRED),"fake-token")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"reference.png";Image.new("RGBA",(1800,100),(80,100,120,128)).save(p)
            with Image.open(io.BytesIO(reference_bytes(p))) as im:self.assertEqual(im.width,1600);self.assertEqual(im.mode,"RGB")
            with patch("vectorstudio.siwc_complex.http.client.HTTPSConnection") as conn:
                with self.assertRaises(ValueError):propose(spec["scene"],session,"test",reference=p)
                conn.assert_not_called()
                response=io.BytesIO(events);response.status=200;conn.return_value.getresponse.return_value=response
                result=propose(spec["scene"],session,"test",reference=p,consent=True)
                self.assertEqual(result["scene"],spec["scene"])
                body=json.loads(conn.return_value.request.call_args.args[2])
                self.assertEqual(body["input"][0]["content"][1]["type"],"input_image")
                self.assertNotIn(str(p),json.dumps(body))
                self.assertFalse(body["store"])
if __name__=="__main__":unittest.main()
