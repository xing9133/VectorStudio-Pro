import tempfile
import unittest
from pathlib import Path
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml,tag
from vectorstudio.asset_attribution import collect
from vectorstudio.project_file import save_project,load_project

ASSET=b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80">
<defs><linearGradient id="paint"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/></linearGradient></defs>
<rect x="5" y="5" width="70" height="70" fill="url(#paint)"/></svg>'''
SOURCES=[{"provenance":"Original test fixture","license":"Original project symbol"}]

class DuplicateTests(unittest.TestCase):
    def test_asset_duplicate_remaps_defs_preserves_credit_and_project(self):
        doc=SVGDocument.blank(320,240)
        original=doc.add_asset(ASSET,(10,10,90,90),sources=SOURCES)
        before=xml(doc.root)
        before_im=doc.preview()
        copied,=doc.duplicate_objects([original],100,0)
        after=xml(doc.root)
        self.assertNotEqual(before,after)
        image=doc.preview()
        self.assertEqual(image.crop((110,10,190,90)).tobytes(),
                         before_im.crop((10,10,90,90)).tobytes())
        self.assertEqual(image.crop((10,10,90,90)).tobytes(),
                         before_im.crop((10,10,90,90)).tobytes())
        ids=[n.get("id") for n in doc.root.iter() if n.get("id")]
        self.assertEqual(len(ids),len(set(ids)))
        new_ids={n.get("id") for n in doc.nodes[copied].iter()}
        for n in doc.nodes[copied].iter():
            for v in n.attrib.values():
                if v.startswith("url(#"):self.assertIn(v[5:-1],new_ids)
        self.assertEqual(collect(doc)[0]["instances"],2)
        self.assertEqual(collect(doc)[0]["sources"],SOURCES)
        doc.undo();self.assertEqual(xml(doc.root),before)
        doc.redo();self.assertEqual(xml(doc.root),after)
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"copy.vsproj"
            save_project(p,Image.new("RGBA",(320,240),"white"),doc)
            _,loaded=load_project(p)
            self.assertEqual(collect(loaded),collect(doc))
            self.assertEqual(loaded.preview().tobytes(),image.tobytes())

    def test_multi_selection_order_and_lock_rollback(self):
        doc=SVGDocument.blank(320,240)
        a=doc.add_text("ATP8A1",15,30,size=14)
        b=doc.add_text("ABCA1",15,60,size=14)
        doc.name_object_set([a,b],"cholesterol")
        keys=doc.duplicate_objects([b,a],80,0)
        self.assertEqual([doc.nodes[k].text for k in keys],["ATP8A1","ABCA1"])
        self.assertEqual(doc.object_sets()["cholesterol"],[a,b])
        doc.lock(a)
        before=xml(doc.root)
        with self.assertRaises(ValueError):doc.duplicate_objects([a,b])
        self.assertEqual(xml(doc.root),before)

    def test_external_object_reference_refused_atomically(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"ref.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect id="a" width="10" height="10"/><use id="b" href="#a" x="20"/></svg>',encoding="utf-8")
            doc=SVGDocument(p)
            before=xml(doc.root)
            with self.assertRaises(ValueError):doc.duplicate_objects(["b"])
            self.assertEqual(xml(doc.root),before)
            a,b=doc.duplicate_objects(["b","a"],0,20)
            self.assertEqual(doc.nodes[b].get("href"),"#"+a)

if __name__=="__main__":unittest.main()
