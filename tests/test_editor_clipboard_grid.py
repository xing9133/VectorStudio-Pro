import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.grid_snap import snap_delta

FIXTURE='<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200" viewBox="0 0 300 200"><defs><linearGradient id="g"><stop offset="0" stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient></defs><rect id="a" x="20" y="30" width="40" height="20" fill="url(#g)"/><rect id="b" x="100" y="50" width="30" height="40" fill="green"/></svg>'
class ClipboardTests(unittest.TestCase):
    def test_snapshot_survives_edit_and_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"x.svg";p.write_text(FIXTURE)
            doc=SVGDocument(p);before=xml(doc.root)
            snapshot=doc.copy_objects(["a"])
            pixels=doc.preview().crop((20,30,60,50)).tobytes()
            self.assertEqual(xml(doc.root),before)
            self.assertEqual(len(doc.history),0)
            doc.style("a",fill="#000000")
            doc.delete_objects(["a"]);self.assertNotIn("a",doc.nodes)
            key,=doc.paste_objects(snapshot,40,60)
            self.assertEqual(doc.nodes[key].get("fill"),"url(#g)")
            self.assertEqual(doc.preview().crop((60,90,100,110)).tobytes(),pixels)
            doc.undo();self.assertNotIn(key,doc.nodes)
            doc.undo();self.assertIn("a",doc.nodes)
            doc.undo();self.assertEqual(xml(doc.root),before)
    def test_delete_reference_lock_and_set_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"x.svg"
            p.write_text(FIXTURE.replace("</svg>",'<use id="u" href="#a" x="100" y="0"/></svg>'))
            d=SVGDocument(p);before=xml(d.root)
            with self.assertRaises(ValueError):d.delete_objects(["a"])
            self.assertEqual(xml(d.root),before)
            d.delete_objects(["a","u"]);self.assertNotIn("a",d.nodes)
            d.undo();self.assertEqual(xml(d.root),before)
            d.lock("b");state=xml(d.root)
            with self.assertRaises(ValueError):d.delete_objects(["b"])
            self.assertEqual(xml(d.root),state)
            d.undo();d.name_object_set(["a","b"],"set")
            state=xml(d.root)
            with self.assertRaises(ValueError):d.delete_objects(["b"])
            self.assertEqual(xml(d.root),state)
    def test_grid_snap(self):
        self.assertEqual(snap_delta((12,23,40,50),8,7,(0,0)),(8,7))
        self.assertEqual(snap_delta((12,23,40,50),5,4,(0,0)),(8,7))
        self.assertEqual(snap_delta((12,23,40,50),5,4,(0,0),tolerance=2),(5,4))
        self.assertEqual(snap_delta((12,23,40,50),5,4,(5,5)),(3,2))
        with self.assertRaises(ValueError):snap_delta((0,0,10,10),1,1,(0,0),0)
if __name__=="__main__":unittest.main()
