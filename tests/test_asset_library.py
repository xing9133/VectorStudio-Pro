import tempfile,unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from vectorstudio.asset_svg import normalize,build_group,digest
from vectorstudio.asset_library import Library
from vectorstudio.svg_document import SVGDocument,render,xml

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50" viewBox="0 0 100 50"><defs><linearGradient id="g"><stop offset="0" stop-color="#f00"/><stop offset="1" stop-color="#00f"/></linearGradient></defs><g style="fill:url(#g)"><ellipse id="body" cx="50" cy="25" rx="45" ry="20"/><path d="M10 25 L90 25" stroke="white"/></g></svg>'
CANVAS='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><rect id="bg" width="200" height="120" fill="white"/></svg>'
class AssetsTests(unittest.TestCase):
    def test_library_dedup_search_and_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);source=p/"input";source.mkdir();(source/"sub").mkdir()
            (source/"sub"/"线粒体.svg").write_bytes(SVG);(source/"copy.svg").write_bytes(SVG)
            (source/"unsafe.svg").write_bytes(SVG.replace(b'<ellipse',b'<script/><ellipse'))
            lib=Library(p/"lib");r=lib.scan(source)
            self.assertEqual((r["added"],r["duplicates"],r["rejected"]),(1,1,1))
            rows=lib.search();self.assertEqual(len(rows),1);key=rows[0]["id"]
            self.assertTrue(lib.thumbnail(key).is_file())
            self.assertEqual(digest(lib.get(key)),key)
            lib.update(key,name="线粒体 mitochondrion",category="细胞器",tags="organelle",favorite=True)
            self.assertEqual(lib.search("线粒体 organelle")[0]["id"],key)
            self.assertEqual((source/"copy.svg").read_bytes(),SVG)
            self.assertEqual(Library(p/"lib").search()[0]["favorite"],1)
    def test_insert_two_gradient_instances_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"source.svg";src.write_text(CANVAS);doc=SVGDocument(src)
            original=doc.preview().tobytes()
            for box in ((0,0,100,50),(100,60,200,110)):
                group=build_group(SVG,doc.root,box);doc.change(lambda:doc.root.append(group))
            self.assertNotEqual(doc.preview().tobytes(),original)
            ids=[n.get("id") for n in doc.root.iter() if n.get("id")]
            self.assertEqual(len(ids),len(set(ids)))
            self.assertEqual(len([n for n in doc.root.iter() if n.tag.endswith("linearGradient")]),2)
            q=p/"export.svg";doc.export(q)
            self.assertEqual(SVGDocument(q).preview().tobytes(),doc.preview().tobytes())
            doc.undo();doc.undo();self.assertEqual(doc.preview().tobytes(),original)
    def test_unsafe_refs_and_viewport(self):
        for data in (SVG.replace(b'url(#g)',b'url(https://example.invalid/a)'),SVG.replace(b'url(#g)',b'url(#missing)'),SVG.replace(b'width="100"',b'width="100000000"'),SVG.replace(b'<ellipse',b'<image/><ellipse'),SVG.replace(b'<ellipse',b'<style>g ellipse{fill:red}</style><ellipse')):
            with self.assertRaises(ValueError):normalize(data)
