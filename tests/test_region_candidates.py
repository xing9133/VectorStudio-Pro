import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.region_candidates import candidates
from vectorstudio.ai_regions import parse_regions,identity,load,suggest,SCHEMA
from vectorstudio.ai_vision import VisionConfig

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><path id="p" fill="#cc8844" d="M20 20 L60 20 L60 50 L20 50 Z"/><ellipse id="e" cx="40" cy="35" rx="10" ry="5" fill="#113366"/><line id="l" x1="30" y1="30" x2="50" y2="30" stroke="#000000"/><line id="cross" x1="30" y1="30" x2="100" y2="30" stroke="#000000"/><rect id="outside" x="110" y="60" width="20" height="20"/><rect id="lock" x="22" y="22" width="3" height="3" data-vs-locked="1"/></svg>'

class RegionCandidateTests(unittest.TestCase):
    def test_read_only_cross_color_and_line_selection(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            d=SVGDocument(p);before=xml(d.root)
            r=candidates(d,(10,10,70,60))
            self.assertEqual(r["contained"],["p","e","l"])
            self.assertEqual(r["crossing"],["cross"])
            self.assertEqual(r["skipped"],1)
            self.assertEqual(xml(d.root),before)
            d.name_object_set(r["contained"],"reviewed example")
            self.assertEqual(d.object_sets()["reviewed example"],["p","e","l"])

    def test_proposals_validated_and_bound_to_source(self):
        im=Image.new("RGBA",(200,100),"white")
        data={"regions":[{"kind":"arrow","name":"visible arrow","box":[100,200,300,400]}]}
        self.assertEqual(parse_regions(data,im.size)[0]["pixel_box"],[20,20,80,60])
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"regions.json"
            p.write_text(json.dumps({"schema":SCHEMA,"source":identity(im),**data}))
            self.assertFalse(load(p,im)[0]["approved"])
            with self.assertRaises(ValueError):load(p,Image.new("RGBA",im.size,"red"))
        for box in ([900,0,200,20],[0,0,0,20],[0,0,float("nan"),20]):
            with self.assertRaises(ValueError):parse_regions({"regions":[{"kind":"arrow","name":"x","box":box}]},im.size)

    def test_no_upload_without_consent_and_no_approval(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"source.png";dest=p/"regions.json"
            im=Image.new("RGBA",(200,100),"white");im.save(src)
            reply={"choices":[{"message":{"content":json.dumps({"regions":[{"kind":"organelle","name":"candidate","box":[100,100,300,300]}]})}}]}
            config=VisionConfig("http://127.0.0.1:1234/v1","fixture")
            with patch("vectorstudio.ai_regions.request_json",return_value=reply) as call:
                with self.assertRaises(ValueError):suggest(src,dest,config,"test",consent=False)
                call.assert_not_called()
                r=suggest(src,dest,config,"test",consent=True)
                self.assertEqual(r["approved"],0)
                self.assertFalse(load(dest,im)[0]["approved"])
                call.assert_called_once()
