import json,tempfile,unittest
from pathlib import Path
from vectorstudio.complex_examples import example
from vectorstudio.complex_scene import validate,dumps,loads,boxes
from vectorstudio.complex_draw import render
from vectorstudio.orthogonal_router import route,clear,expand
from vectorstudio.siwc_complex import parse
from vectorstudio.svg_document import SVGDocument,tag

class ComplexTests(unittest.TestCase):
    def test_orthogonal_obstacle(self):
        boxes={"a":(100,200,180,260),"b":(600,200,680,260),"obstacle":(300,150,450,320)}
        points=route("a","b",boxes,(800,500))
        self.assertGreaterEqual(len(points),4)
        self.assertTrue(all(a[0]==b[0] or a[1]==b[1] for a,b in zip(points,points[1:])))
        self.assertTrue(all(clear(a,b,[expand(boxes["obstacle"],8)]) for a,b in zip(points,points[1:])))
        self.assertEqual(points,route("a","b",boxes,(800,500)))
    def test_schema_and_model_cannot_edit_graph(self):
        spec=example();self.assertEqual(loads(dumps(spec)),spec)
        raw=json.dumps({k:spec[k] for k in ("canvas","regions","placements")})
        self.assertEqual(parse(spec["scene"],raw),spec)
        for bad in ({**spec,"placements":spec["placements"][:-1]},
                    {**spec,"regions":[{**spec["regions"][0],"parent":"missing"}]},
                    {**spec,"placements":[{**spec["placements"][0],"box":[.9,.9,.5,.5]},*spec["placements"][1:]]}):
            with self.assertRaises(ValueError):validate(bad)
        with self.assertRaises(ValueError):parse(spec["scene"],json.dumps({"canvas":spec["canvas"],"regions":[],"placements":[],"edges":[]}))
    def test_actual_complex_export(self):
        spec=example()
        self.assertGreaterEqual(len(spec["scene"]["nodes"]),15)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"actual";report=render(spec,p,asset_first=False)
            self.assertTrue(report["pixel_exact_reopen"])
            self.assertEqual(len(report["regions"]),6)
            self.assertEqual(len(report["nodes"]),len(spec["scene"]["nodes"]))
            self.assertGreaterEqual(sum(e["routed"] for e in report["edges"]),12)
            self.assertFalse(any(w["code"] in ("node_overlap","region_overlap") for w in report["warnings"]))
            doc=SVGDocument(p/"drawing.svg")
            self.assertFalse(any(tag(n)=="image" for n in doc.root.iter()))
            self.assertTrue(all(k in doc.nodes for k in report["nodes"].values()))
            self.assertTrue(all(k["object"] in doc.nodes for k in report["regions"].values()))
if __name__=="__main__":unittest.main()
