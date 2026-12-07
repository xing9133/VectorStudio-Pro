import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml,render
from vectorstudio.semantic_regions import plan,reviewed,same
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300"><rect id="background" x="0" y="0" width="400" height="300" fill="#ffffff"/><path id="mixed" d="M 40 40 L 70 40 L 70 70 L 40 70 Z M 250 150 L 280 150 L 280 180 L 250 180 Z" fill="#88aacc"/><circle id="middle" cx="150" cy="150" r="20" fill="#cc8866"/><rect id="detail" x="48" y="48" width="8" height="8" fill="#222222"/></svg>'
def region(key,label,x,y,X,Y):return {"id":key,"label":label,"polygon":[[x,y],[X,y],[X,Y],[x,Y]]}
class RegionTests(unittest.TestCase):
    def test_open_category_group_move_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_bytes(SVG);d=SVGDocument(p);orig=xml(d.root);before=d.preview()
            root,report=plan(d,[region("new","Previously unseen object",25,25,85,85),region("other","Arbitrary second object",235,135,295,195)])
            self.assertEqual(orig,xml(d.root))
            self.assertTrue(same(before,render(root)))
            self.assertEqual([r["status"] for r in report["regions"]],["partial_group","partial_group"])
            self.assertFalse(report["semantic_completeness_verified"])
            out=Path(tmp)/"grouped.svg";out.write_bytes(xml(root));g=SVGDocument(out);snapshot=xml(g.root)
            gid=report["regions"][0]["group_id"];other=report["regions"][1]["group_id"];other_xml=xml(g.nodes[other])
            g.transform(gid,dx=10,dy=10)
            self.assertFalse(same(before,g.preview()));self.assertEqual(xml(g.nodes[other]),other_xml)
            self.assertTrue(g.undo());self.assertEqual(xml(g.root),snapshot)
    def test_reviewed_mask_checks(self):
        with self.assertRaises(ValueError):reviewed([region("a","A",20,20,80,80),region("b","B",60,60,100,100)],(400,300))
        with self.assertRaises(ValueError):reviewed([region("a","A",0,0,399,299)],(400,300))
        with self.assertRaises(ValueError):reviewed([region("a","A",30,30,90,90),region("a","B",150,150,200,200)],(400,300))
if __name__=="__main__":unittest.main()


class LocalComponentTests(unittest.TestCase):
    def test_components_separated_even_inside_same_box(self):
        from vectorstudio.spatial_paths import split
        from vectorstudio.semantic_regions import plan_items
        source='<svg xmlns="http://www.w3.org/2000/svg" width="120" height="100" viewBox="0 0 120 100"><path id="mixed" fill="#884422" d="M 10 10 L 20 10 L 20 20 L 10 20 Z M 40 40 L 50 40 L 50 50 L 40 50 Z M 90 70 L 100 70 L 100 80 L 90 80 Z"/></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            from copy import deepcopy
            root=deepcopy(d.root);facts=split(root,region=(5,5,55,55),local_components=True)
            self.assertEqual(facts["new_paths"],3)
            self.assertTrue(same(d.preview(),render(root)))
            pts=[[5,5],[55,5],[55,25],[25,25],[25,55],[5,55]]
            # Use a triangular contour whose bounding box contains both
            # local components, but only the first belongs to the mask.
            items=reviewed([{"id":"a","label":"A","polygon":pts}],d.preview().size)
            _,old=plan_items(d,items,precise_masks=True)
            root,new=plan_items(d,items,precise_masks=True,local_components=True)
            self.assertEqual(old["regions"][0]["status"],"unresolved")
            self.assertEqual(new["regions"][0]["status"],"partial_group")
            self.assertEqual(new["regions"][0]["visible_pixels"],100)
            self.assertTrue(same(d.preview(),render(root)))


class FootprintBudgetTests(unittest.TestCase):
    def test_deep_scan_keeps_same_mask_and_recovers_later_geometry(self):
        import numpy as np
        from PIL import Image
        from vectorstudio.semantic_regions import plan_items
        source='<svg xmlns="http://www.w3.org/2000/svg" width="140" height="100" viewBox="0 0 140 100"><circle id="a" cx="35" cy="35" r="12" fill="#008855"/><circle id="b" cx="85" cy="35" r="12" fill="#aa8844"/></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            before=d.preview();m=np.asarray(before.getchannel("A"))>0
            items=[({"id":"both","label":"Two components"},m,Image.fromarray(m).getbbox())]
            _,low=plan_items(d,items,precise_masks=True,footprint_limit=1)
            root,high=plan_items(d,items,precise_masks=True,footprint_limit=8)
            a,b=low["regions"][0],high["regions"][0]
            self.assertEqual(a["status"],"partial_group")
            self.assertEqual(a["footprint_budget_skips"],1)
            self.assertEqual(b["status"],"partial_group")
            self.assertGreater(b["visible_pixels"],a["visible_pixels"])
            self.assertEqual(b["region_pixels"],a["region_pixels"])
            self.assertEqual(b["visible_pixels"],int(m.sum()))
            self.assertTrue(same(before,render(root)))
            with self.assertRaises(ValueError):plan_items(d,items,precise_masks=True,footprint_limit=1201)
