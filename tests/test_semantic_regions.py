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
